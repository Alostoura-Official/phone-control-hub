function adb_control(command, varargin)
%ADB_CONTROL Phone Control Hub — MATLAB backend (Core API controller).
%
%   Implements the Core API command set from docs/API.md as a MATLAB
%   function instead of an HTTP server: devices, shell, tap, swipe, key,
%   text, screenshot, apps, info, battery.
%
%   Every command spawns the `adb` binary via system(); no toolboxes and
%   no external dependencies are required.
%
%   USAGE (inside MATLAB/Octave):
%     adb_control('devices')
%     adb_control('info',      'serial', 'emulator-5554')
%     adb_control('shell',     'serial', 'emulator-5554', 'command', 'dumpsys battery')
%     adb_control('tap',       'serial', 'emulator-5554', 'x', 540, 'y', 1200)
%     adb_control('swipe',     'serial', 'emulator-5554', 'x1', 540, 'y1', 1500, ...
%                 'x2', 540, 'y2', 500, 'duration', 300)
%     adb_control('key',       'serial', 'emulator-5554', 'keycode', 4)
%     adb_control('text',      'serial', 'emulator-5554', 'text', 'Hello World')
%     adb_control('screenshot','serial', 'emulator-5554', 'out', 'shot.png')
%     adb_control('apps',      'serial', 'emulator-5554')
%     adb_control('battery',   'serial', 'emulator-5554')
%
%   Results are returned as tables / strings and also printed to the console.
%
%   See docs/API.md for the full unified contract this implements.

    if nargin < 1
        help('adb_control');
        error('adb_control:usage', 'a command is required (see help adb_control)');
    end

    % ---- parse name/value pairs ----------------------------------------
    opts = struct('serial', '', 'command', '', 'x', NaN, 'y', NaN, ...
                  'x1', NaN, 'y1', NaN, 'x2', NaN, 'y2', NaN, ...
                  'duration', 300, 'keycode', NaN, 'text', '', 'out', '');
    assert(mod(numel(varargin), 2) == 0, ...
        'adb_control:usage', 'options must be name/value pairs');
    for k = 1:2:numel(varargin)
        key = lower(varargin{k});
        assert(isfield(opts, key), 'adb_control:usage', 'unknown option: %s', key);
        opts.(key) = varargin{k+1};
    end

    switch lower(command)
        case 'devices'
            result = pch_devices();

        case 'info'
            need_serial(opts);
            result = pch_parse_getprop(pch_shell(opts.serial, 'getprop'));

        case 'shell'
            need_serial(opts);
            assert(~isempty(opts.command), 'adb_control:usage', ...
                '''command'' option is required');
            result = pch_shell(opts.serial, opts.command);

        case 'tap'
            need_serial(opts);
            assert(~isnan(opts.x) && ~isnan(opts.y), 'adb_control:usage', ...
                '''x'' and ''y'' options are required');
            pch_shell(opts.serial, sprintf('input tap %d %d', opts.x, opts.y));
            result = true;

        case 'swipe'
            need_serial(opts);
            assert(all(~isnan([opts.x1 opts.y1 opts.x2 opts.y2])), ...
                'adb_control:usage', 'x1/y1/x2/y2 options are required');
            pch_shell(opts.serial, sprintf('input swipe %d %d %d %d %d', ...
                opts.x1, opts.y1, opts.x2, opts.y2, opts.duration));
            result = true;

        case 'key'
            need_serial(opts);
            assert(~isnan(opts.keycode), 'adb_control:usage', ...
                '''keycode'' option is required');
            pch_shell(opts.serial, sprintf('input keyevent %d', opts.keycode));
            result = true;

        case 'text'
            need_serial(opts);
            assert(~isempty(opts.text), 'adb_control:usage', ...
                '''text'' option is required');
            encoded = pch_urlencode(opts.text);
            pch_shell(opts.serial, sprintf('input text ''%s''', encoded));
            result = true;

        case 'screenshot'
            need_serial(opts);
            assert(~isempty(opts.out), 'adb_control:usage', ...
                '''out'' option is required (output png path)');
            result = pch_screenshot(opts.serial, opts.out);

        case 'apps'
            need_serial(opts);
            result = pch_apps(opts.serial);

        case 'battery'
            need_serial(opts);
            result = pch_battery(opts.serial);

        otherwise
            error('adb_control:usage', 'unknown command: %s', command);
    end

    if nargout > 0
        varargout{1} = result;
    else
        disp(result);
    end
end

% =========================================================================
% Internals
% =========================================================================

function need_serial(opts)
    assert(~isempty(opts.serial), 'adb_control:usage', ...
        '''serial'' option is required for this command');
end

function out = pch_adb(args)
% run `adb <args>`, return stdout lines
    [status, out] = system(sprintf('adb %s', args));
    if status ~= 0 && isempty(out)
        error('adb_control:adb', 'adb error: exit code %d', status);
    end
    out = strsplit(out, '\n');
    out = out(~cellfun(@isempty, out));
end

function out = pch_shell(serial, command)
    out = pch_adb(sprintf('-s %s shell %s', pch_q(serial), pch_q(command)));
end

function s = pch_q(s)
% minimal single-quote shell escaping
    s = strrep(s, '''', '''''');
    s = ['''' s ''''];
end

function devs = pch_devices()
    lines = pch_adb('devices');
    serial = strings(0); state = strings(0);
    for i = 2:numel(lines)           % skip "List of devices attached"
        parts = strsplit(strtrim(lines{i}));
        if numel(parts) >= 2
            serial(end+1) = string(parts{1});
            state(end+1)  = string(parts{2});
        end
    end
    devs = table(serial, state);
end

function props = pch_parse_getprop(lines)
    keys = strings(0); values = strings(0);
    expr = '^\[(.+?)\]: \[(.*?)\]';
    for i = 1:numel(lines)
        t = regexp(lines{i}, expr, 'tokens', 'once');
        if ~isempty(t)
            keys(end+1)   = string(t{1});
            values(end+1) = string(t{2});
        end
    end
    props = table(keys, values, 'VariableNames', {'property', 'value'});
end

function apps = pch_apps(serial)
    lines = pch_shell(serial, 'pm list packages -f');
    pkg = strings(0); path = strings(0);
    for i = 1:numel(lines)
        line = strtrim(lines{i});
        if startsWith(line, 'package:')
            rest = line(9:end);
            eq = strfind(rest, '=');
            if ~isempty(eq)
                pkg(end+1)  = string(rest(eq(1)+1:end));
                path(end+1) = string(rest(1:eq(1)-1));
            end
        end
    end
    apps = table(pkg, path, 'VariableNames', {'package', 'apk_path'});
    apps = sortrows(apps, 'package');
end

function out_path = pch_screenshot(serial, out_path)
% pull the PNG as base64 to survive text-mode adb, then decode
    b64 = pch_shell(serial, 'screencap -p | base64');
    joined = strjoin(b64, '');
    raw = uint8(zeros(0));
    alphabet = 'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/';
    b64 = regexprep(joined, '\s', '');
    n = floor(numel(b64) / 4) * 4;
    bytes = zeros(floor(n * 3 / 4), 1);
    b = 0;
    for i = 1:4:n
        v = (strfind(alphabet, b64(i)) - 1) * 262144 + ...
            (strfind(alphabet, b64(i+1)) - 1) * 4096 + ...
            (strfind(alphabet, b64(i+2)) - 1) * 64 + ...
            (strfind(alphabet, b64(i+3)) - 1);
        bytes(b+1) = floor(v / 65536);
        bytes(b+2) = mod(floor(v / 256), 256);
        bytes(b+3) = mod(v, 256);
        b = b + 3;
    end
    raw = uint8(bytes);
    fid = fopen(out_path, 'w');
    fwrite(fid, raw, 'uint8');
    fclose(fid);
    fprintf('saved %s (%d bytes)\n', out_path, numel(raw));
end

function battery = pch_battery(serial)
    lines = pch_shell(serial, 'dumpsys battery');
    wanted = {'level', 'status', 'powered', 'health', 'temperature', 'voltage'};
    battery = struct();
    expr = '^\s*(\w[\w ]*?): (.+?)\s*$';
    for i = 1:numel(lines)
        t = regexp(lines{i}, expr, 'tokens', 'once');
        if ~isempty(t)
            key = lower(t{1});
            if any(strcmp(key, wanted))
                battery.(key) = t{2};
            end
        end
    end
end

function encoded = pch_urlencode(s)
    keep = [char('a':'z'), char('A':'Z'), '0':'9', '-', '_', '.', '~'];
    encoded = '';
    chars = char(s);
    for i = 1:numel(chars)
        c = chars(i);
        if any(c == keep)
            encoded = [encoded, c];
        else
            encoded = sprintf('%s%%%02X', encoded, c);
        end
    end
end
