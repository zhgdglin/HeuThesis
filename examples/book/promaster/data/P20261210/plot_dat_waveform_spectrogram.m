% Display waveform and spectrogram for each DAT file in this folder.
% DAT format: 512-byte header followed by little-endian signed 24-bit samples.

dataDir = fileparts(mfilename('fullpath'));
files = dir(fullfile(dataDir, '*.dat'));

if isempty(files)
    error('No .dat files found in: %s', dataDir);
end

[~, order] = sort({files.name});
files = files(order);

headerBytes = 512;
bytesPerSample = 3;
nfft = 1024;
hop = 256;
maxWavePoints = 200000;
viewFrequencyHz = [8000 15000];
colorRangeDb = 45;
fig = figure('Name', 'DAT waveform and spectrogram', ...
    'NumberTitle', 'off', 'Color', 'w');

for fileIndex = 1:numel(files)
    filePath = fullfile(dataDir, files(fileIndex).name);
    fileInfo = dir(filePath);
    payloadBytes = fileInfo.bytes - headerBytes;

    if payloadBytes <= 0 || mod(payloadBytes, bytesPerSample) ~= 0
        error('Unexpected DAT file size or header length: %s', filePath);
    end

    fid = fopen(filePath, 'rb');
    if fid < 0
        error('Could not open file: %s', filePath);
    end
    closeFile = onCleanup(@() fclose(fid));

    header = fread(fid, headerBytes, '*uint8');
    if numel(header) ~= headerBytes || ~isequal(char(header(1:2).'), 'XX')
        error('Invalid or incomplete DAT header: %s', filePath);
    end

    headerText = char(header(:).');
    rateToken = regexp(headerText, ...
        'Sample Rate\s*:\s*([0-9]+(?:\.[0-9]+)?)\s*Hz', 'tokens', 'once');
    if isempty(rateToken)
        error('Could not find sample rate in DAT header: %s', filePath);
    end
    Fs = str2double(rateToken{1});
    if ~isfinite(Fs) || Fs <= 0
        error('Invalid sample rate in DAT header: %s', filePath);
    end

    raw = fread(fid, payloadBytes, '*uint8');
    clear closeFile
    if numel(raw) ~= payloadBytes
        error('Incomplete sample data in: %s', filePath);
    end

    sampleBytes = reshape(uint32(raw), bytesPerSample, []);
    unsignedSamples = sampleBytes(1, :) ...
        + bitshift(sampleBytes(2, :), 8) ...
        + bitshift(sampleBytes(3, :), 16);
    x = double(unsignedSamples(:));
    x(x >= 2^23) = x(x >= 2^23) - 2^24;
    clear raw sampleBytes unsignedSamples

    if numel(x) < nfft
        error('Not enough samples for the spectrogram in: %s', filePath);
    end

    nSamples = numel(x);
    frameCount = floor((nSamples - nfft) / hop) + 1;
    window = 0.5 - 0.5 * cos(2 * pi * (0:nfft-1)' / (nfft-1));
    spectrum = zeros(nfft / 2 + 1, frameCount, 'single');

    for frameIndex = 1:frameCount
        firstSample = (frameIndex - 1) * hop + 1;
        frame = x(firstSample:firstSample+nfft-1);
        frame = frame - mean(frame);
        transformed = fft(frame .* window, nfft);
        spectrum(:, frameIndex) = single(abs(transformed(1:nfft/2+1)));
    end

    frequency = (0:nfft/2)' * (Fs / nfft);
    frequencyMask = frequency >= viewFrequencyHz(1) ...
        & frequency <= min(viewFrequencyHz(2), Fs / 2);
    if ~any(frequencyMask)
        error('The requested display frequency range is outside the sample band.');
    end
    spectrumDisplay = spectrum(frequencyMask, :);
    spectrumMax = max(spectrumDisplay(:));
    if spectrumMax > 0
        spectrumDb = 20 * log10(spectrumDisplay / spectrumMax + eps('single'));
    else
        spectrumDb = -colorRangeDb * ones(size(spectrumDisplay), 'single');
    end
    clear spectrum spectrumDisplay

    frameTime = ((0:frameCount-1) * hop + nfft/2) / Fs;
    displayFrequency = frequency(frequencyMask) / 1000;

    clf(fig);
    layout = tiledlayout(fig, 2, 1, 'TileSpacing', 'compact', 'Padding', 'compact');

    ax1 = nexttile(layout);
    stride = max(1, ceil(nSamples / maxWavePoints));
    sampleIndex = 1:stride:nSamples;
    plot(ax1, (sampleIndex - 1) / Fs, x(sampleIndex), 'k-');
    grid(ax1, 'on');
    xlim(ax1, [0 (nSamples - 1) / Fs]);
    ylabel(ax1, 'Amplitude (raw counts)');
    title(ax1, 'Waveform');

    ax2 = nexttile(layout);
    imagesc(ax2, frameTime, displayFrequency, spectrumDb);
    set(ax2, 'YDir', 'normal');
    ylim(ax2, [displayFrequency(1) displayFrequency(end)]);
    xlim(ax2, [0 (nSamples - 1) / Fs]);
    caxis(ax2, [-colorRangeDb 0]);
    xlabel(ax2, 'Time (s)');
    ylabel(ax2, 'Frequency (kHz)');
    title(ax2, sprintf('Spectrogram (%.1f-%.1f kHz, relative dB; use zoom toolbar)', ...
        displayFrequency(1), displayFrequency(end)));
    cb = colorbar(ax2);
    cb.Label.String = 'Relative level (dB)';

    sgtitle(layout, sprintf('%s | Fs = %.2f kHz | %d/%d  (press any key for next, q to quit)', ...
        files(fileIndex).name, Fs / 1000, fileIndex, numel(files)), ...
        'Interpreter', 'none');
    drawnow;

    if fileIndex < numel(files)
        keyPressed = waitforbuttonpress;
        if ~ishandle(fig)
            break;
        end
        if keyPressed && strcmpi(get(fig, 'CurrentCharacter'), 'q')
            break;
        end
    end
end
