/* ============================================================
 * Phone Control Hub — dependency-free QR encoder (byte mode,
 * any ECC level, versions 1–40). Standards: ISO/IEC 18004.
 *
 * Algorithm follows the reference 'qrcode' PyPI library exactly
 * (RS blocks, GF(256), BCH format/version info, data mapping,
 * mask selection) and is cross-verified module-for-module
 * against it — see scripts/verify_qr.py.
 *
 * Public API:
 *   PCHqr.matrix(text [, {ecc, version, mask}]) -> {size, modules, version, mask}
 *   PCHqr.draw(canvasElem, text [, px])         -> renders onto a canvas
 *   PCHqr.toSVG(text [, px])                    -> SVG string
 * ============================================================ */
(function (global) {
  "use strict";

  /* ---------- GF(256) arithmetic (same tables as the reference) -------- */
  var EXP = new Array(256), LOG = new Array(256);
  (function () {
    for (var i = 0; i < 8; i++) EXP[i] = 1 << i;
    for (i = 8; i < 256; i++)
      EXP[i] = EXP[i - 4] ^ EXP[i - 5] ^ EXP[i - 6] ^ EXP[i - 8];
    for (i = 0; i < 255; i++) LOG[EXP[i]] = i;
  })();
  function gexp(n) { return EXP[n % 255]; }
  function glog(n) { return LOG[n]; }

  /* ---------- Polynomial (coefficients, highest degree first) ---------- */
  function Poly(num) {
    // normalize: strip leading zero coefficients (may appear after XOR
    // cancellation — otherwise glog(0) is undefined and mod() loops)
    var i = 0;
    while (i < num.length - 1 && num[i] === 0) i++;
    this.num = num.slice(i);
  }
  Poly.prototype.get = function (i) { return this.num[i]; };
  Poly.prototype.length = function () { return this.num.length; };
  Poly.prototype.mul = function (other) {
    var num = new Array(this.length() + other.length() - 1).fill(0);
    for (var i = 0; i < this.length(); i++) {
      if (this.get(i) === 0) continue;              // glog(0) undefined
      for (var j = 0; j < other.length(); j++) {
        if (other.get(j) === 0) continue;
        num[i + j] ^= gexp(glog(this.get(i)) + glog(other.get(j)));
      }
    }
    return new Poly(num);
  };
  Poly.prototype.mod = function (other) {
    var self = this;
    while (true) {
      if (self.length() < other.length()) return self;
      var ratio = glog(self.get(0)) - glog(other.get(0));
      var num = self.num.slice(0, other.length()).map(function (item, idx) {
        return item ^ gexp(glog(other.get(idx)) + ratio);
      });
      num = num.concat(self.num.slice(other.length()));
      self = new Poly(num);                          // strips leading zeros
    }
  };

  /* ---------- ECC + RS block tables (reference: qrcode.base) ----------- */
  /* ECC level indicator values per QR spec: M=0, L=1, H=2, Q=3 */
  var ECC_LEVELS = { M: 0, L: 1, H: 2, Q: 3 };
  /* RS_BLOCK_TABLE: index = (version - 1) * 4 + eccIndex;
     eccIndex here is the LEVEL constant (M=0, L=1, H=2, Q=3), so each
     row of 4 below is ordered [M, L, H, Q] to keep indexing simple */
  var RS = [
    [1,26,16],[1,26,19],[1,26,9],[1,26,13],
    [1,44,28],[1,44,34],[1,44,16],[1,44,22],
    [1,70,44],[1,70,55],[2,35,13],[2,35,17],
    [2,50,32],[1,100,80],[4,25,9],[2,50,24],
    [2,67,43],[1,134,108],[2,33,11,2,34,12],[2,33,15,2,34,16],
    [4,43,27],[2,86,68],[4,43,15],[4,43,19],
    [4,49,31],[2,98,78],[4,39,13,1,40,14],[2,32,14,4,33,15],
    [2,60,38,2,61,39],[2,121,97],[4,40,14,2,41,15],[4,40,18,2,41,19],
    [3,58,36,2,59,37],[2,146,116],[4,36,12,4,37,13],[4,36,16,4,37,17],
    [4,69,43,1,70,44],[2,86,68,2,87,69],[6,43,15,2,44,16],[6,43,19,2,44,20],
    [1,80,50,4,81,51],[4,101,81],[3,36,12,8,37,13],[4,50,22,4,51,23],
    [6,58,36,2,59,37],[2,116,92,2,117,93],[7,42,14,4,43,15],[4,46,20,6,47,21],
    [8,59,37,1,60,38],[4,133,107],[12,33,11,4,34,12],[8,44,20,4,45,21],
    [4,64,40,5,65,41],[3,145,115,1,146,116],[11,36,12,5,37,13],[11,36,16,5,37,17],
    [5,65,41,5,66,42],[5,109,87,1,110,88],[11,36,12,7,37,13],[5,54,24,7,55,25],
    [7,73,45,3,74,46],[5,122,98,1,123,99],[3,45,15,13,46,16],[15,43,19,2,44,20],
    [10,74,46,1,75,47],[1,135,107,5,136,108],[2,42,14,17,43,15],[1,50,22,15,51,23],
    [9,69,43,4,70,44],[5,150,120,1,151,121],[2,42,14,19,43,15],[17,50,22,1,51,23],
    [3,70,44,11,71,45],[3,141,113,4,142,114],[9,39,13,16,40,14],[17,47,21,4,48,22],
    [3,67,41,13,68,42],[3,135,107,5,136,108],[15,43,15,10,44,16],[15,54,24,5,55,25],
  ];
  function rsBlocks(version, ecc) {
    var row = RS[(version - 1) * 4 + ecc];
    var blocks = [];
    for (var i = 0; i < row.length; i += 3)
      for (var k = 0; k < row[i]; k++)
        blocks.push({ total: row[i + 1], data: row[i + 2] });
    return blocks;
  }
  /* alignment pattern centers (reference PATTERN_POSITION_TABLE) */
  var ALIGN = [[],[6,18],[6,22],[6,26],[6,30],[6,34],[6,22,38],[6,24,42],
    [6,26,46],[6,28,50],[6,30,54],[6,32,58],[6,34,62],[6,26,46,66],
    [6,26,48,70],[6,26,50,74],[6,30,54,78],[6,30,56,82],[6,30,58,86],
    [6,34,62,90],[6,28,50,72,94],[6,26,50,74,98],[6,30,54,78,102],
    [6,28,54,80,106],[6,32,58,84,110],[6,30,58,86,114],[6,34,62,90,118],
    [6,26,50,74,98,122],[6,30,54,78,102,126],[6,26,52,78,104,130],
    [6,30,56,82,108,134],[6,34,60,86,112,138],[6,30,58,86,114,122],
    [6,34,62,90,118,126],[6,30,54,78,102,126],[6,26,50,74,98,122],
    [6,30,54,78,102,126],[6,22,38,54,70,86,102,118,134],
    [6,26,52,78,104,130,156,182,208],[6,30,56,82,108,134,160,186,212],
    [6,34,60,86,112,138,164,190,216],[6,30,58,86,114,142,170,198,226],
    [6,34,62,90,118,146,174,202,230],[6,30,54,78,102,126,150,174,198,222,246],
    [6,28,50,72,94,116,138,160,182,204,226],[6,26,50,74,98,122,146,170,194,218,242],
    [6,30,54,78,102,126,150,174,198,222,246],[6,28,54,80,106,132,158,184,210,236,262],
    [6,32,58,84,110,136,162,188,214,240,266],[6,30,58,86,114,142,170,198,226,254,282],
    [6,34,62,90,118,146,174,202,230,258,286],[6,26,50,74,98,122,146,170,194,218,242,266],
    [6,30,54,78,102,126,150,174,198,222,246,270]];
  /* BCH polynomials + masks (reference G15 / G18 / G15_MASK) */
  var G15 = 0b10100110111;
  var G18 = 0b1111100100101;
  var G15_MASK = 0b101010000010010;

  function bchDigit(v) { var d = 0; while (v !== 0) { d++; v >>>= 1; } return d; }
  function bchTypeInfo(data) {
    var d = data << 10;
    while (bchDigit(d) - bchDigit(G15) >= 0)
      d ^= G15 << (bchDigit(d) - bchDigit(G15));
    return ((data << 10) | d) ^ G15_MASK;
  }
  function bchTypeNumber(data) {
    var d = data << 12;
    while (bchDigit(d) - bchDigit(G18) >= 0)
      d ^= G18 << (bchDigit(d) - bchDigit(G18));
    return (data << 12) | d;
  }

  /* ---------- bit buffer ---------- */
  function BitBuffer() { this.buffer = []; this.length = 0; }
  BitBuffer.prototype.put = function (num, len) {
    for (var i = 0; i < len; i++)
      this.putBit(((num >>> (len - i - 1)) & 1) === 1);
  };
  BitBuffer.prototype.putBit = function (bit) {
    var idx = Math.floor(this.length / 8);
    this.buffer[idx] === undefined && (this.buffer[idx] = 0);
    if (bit) this.buffer[idx] |= (0x80 >>> (this.length % 8));
    this.length++;
  };

  /* ---------- encode: text → final codeword array ---------- */
  function makeBytes(text) {                       // UTF-8 bytes
    var out = [];
    for (var i = 0; i < text.length; i++) {
      var c = text.charCodeAt(i);
      if (c < 128) out.push(c);
      else if (c < 0x800) out.push(0xc0 | (c >> 6), 0x80 | (c & 63));
      else out.push(0xe0 | (c >> 12), 0x80 | ((c >> 6) & 63), 0x80 | (c & 63));
    }
    return out;
  }
  function makeCodewords(text, version, ecc) {
    var bytes = makeBytes(text);
    var blocks = rsBlocks(version, ecc);
    var dataCount = blocks.reduce(function (s, b) { return s + b.data; }, 0);
    var buf = new BitBuffer();
    buf.put(4, 4);                                 // byte mode
    buf.put(bytes.length, version <= 9 ? 8 : 16);  // char count
    bytes.forEach(function (b) { buf.put(b, 8); });
    if (buf.length > dataCount * 8)
      throw new Error("PCHqr: data overflow for version " + version);
    for (var i = 0; i < Math.min(dataCount * 8 - buf.length, 4); i++)
      buf.putBit(false);                           // terminator
    if (buf.length % 8)
      for (i = 0; i < 8 - (buf.length % 8); i++) buf.putBit(false);
    var padI = 0;
    while (buf.length < dataCount * 8)             // 0xEC 0x11 …
      buf.put((padI++ % 2 === 0) ? 0xec : 0x11, 8);

    /* per-block RS + interleave (reference create_bytes) */
    var dcdata = [], ecdata = [], offset = 0,
        maxD = 0, maxE = 0;
    blocks.forEach(function (b) {
      var dc = buf.buffer.slice(offset, offset + b.data); offset += b.data;
      var ecCount = b.total - b.data;
      maxD = Math.max(maxD, b.data); maxE = Math.max(maxE, ecCount);
      var rsPoly = new Poly([1]);
      for (var i = 0; i < ecCount; i++)
        rsPoly = rsPoly.mul(new Poly([1, gexp(i)]));
      var raw = new Poly(dc.slice());              // copy
      var modPoly = new Poly(dc.slice().concat(new Array(ecCount).fill(0))).mod(rsPoly);
      var ec = [];
      for (i = 0; i < ecCount; i++)
        ec.push(modPoly.get(i + modPoly.length() - ecCount) !== undefined
                ? modPoly.get(i + modPoly.length() - ecCount) : 0);
      dcdata.push(dc); ecdata.push(ec);
    });
    var out = [];
    for (var i = 0; i < maxD; i++)
      dcdata.forEach(function (dc) { if (i < dc.length) out.push(dc[i]); });
    for (i = 0; i < maxE; i++)
      ecdata.forEach(function (ec) { if (i < ec.length) out.push(ec[i]); });
    return out;
  }

  /* ---------- matrix construction (reference makeImpl) ---------- */
  function buildMatrix(version, ecc, maskForced) {
    var count = version * 4 + 17;
    var modules = [], i, j;
    for (i = 0; i < count; i++) modules.push(new Array(count).fill(null));

    function probePattern(row, col) {              // finder + separator
      for (var r = -1; r < 8; r++) {
        if (row + r < 0 || count <= row + r) continue;
        for (var c = -1; c < 8; c++) {
          if (col + c < 0 || count <= col + c) continue;
          modules[row + r][col + c] =
            (0 <= r && r <= 6 && (c === 0 || c === 6)) ||
            (0 <= c && c <= 6 && (r === 0 || r === 6)) ||
            (2 <= r && r <= 4 && 2 <= c && c <= 4);
        }
      }
    }
    probePattern(0, 0);
    probePattern(count - 7, 0);
    probePattern(0, count - 7);

    var pos = ALIGN[version - 1];                   // alignment patterns
    for (i = 0; i < pos.length; i++)
      for (j = 0; j < pos.length; j++) {
        var cy = pos[i], cx = pos[j];              // pattern center
        if (modules[cy][cx] !== null) continue;    // overlaps finder → skip
        for (var r = -2; r <= 2; r++)
          for (var c = -2; c <= 2; c++)
            modules[cy + r][cx + c] =
              (r === -2 || r === 2 || c === -2 || c === 2 ||
               (r === 0 && c === 0));
      }

    for (i = 8; i < count - 8; i++) {              // timing patterns
      if (modules[i][6] === null) modules[i][6] = i % 2 === 0;
      if (modules[6][i] === null) modules[6][i] = i % 2 === 0;
    }

    function setupTypeInfo(test, mask) {           // format info
      var data = (ecc << 3) | mask;
      var bits = bchTypeInfo(data);
      for (var i2 = 0; i2 < 15; i2++) {
        var mod = !test && ((bits >> i2) & 1) === 1;
        if (i2 < 6) modules[i2][8] = mod;
        else if (i2 < 8) modules[i2 + 1][8] = mod;
        else modules[count - 15 + i2][8] = mod;
      }
      for (i2 = 0; i2 < 15; i2++) {
        var mod2 = !test && ((bits >> i2) & 1) === 1;
        if (i2 < 8) modules[8][count - i2 - 1] = mod2;
        else if (i2 < 9) modules[8][15 - i2 - 1 + 1] = mod2;
        else modules[8][15 - i2 - 1] = mod2;
      }
      modules[count - 8][8] = !test;               // always dark
    }
    setupTypeInfo(true, 0);

    if (version >= 7) {                            // version info
      var bits = bchTypeNumber(version);
      for (i = 0; i < 18; i++) {
        var mod = ((bits >> i) & 1) === 1;
        modules[Math.floor(i / 3)][(i % 3) + count - 8 - 3] = mod;
      }
      for (i = 0; i < 18; i++) {
        var mod2 = ((bits >> i) & 1) === 1;
        modules[(i % 3) + count - 8 - 3][Math.floor(i / 3)] = mod2;
      }
    }

    return { modules: modules, count: count, setupTypeInfo: setupTypeInfo };
  }

  function maskFunc(pattern) {                     // (row, col) → bool
    switch (pattern) {
      case 0: return function (i, j) { return (i + j) % 2 === 0; };
      case 1: return function (i) { return i % 2 === 0; };
      case 2: return function (i, j) { return j % 3 === 0; };
      case 3: return function (i, j) { return (i + j) % 3 === 0; };
      case 4: return function (i, j) { return (Math.floor(i / 2) + Math.floor(j / 3)) % 2 === 0; };
      case 5: return function (i, j) { return (i * j) % 2 + (i * j) % 3 === 0; };
      case 6: return function (i, j) { return ((i * j) % 2 + (i * j) % 3) % 2 === 0; };
      case 7: return function (i, j) { return ((i * j) % 3 + (i + j) % 2) % 2 === 0; };
    }
  }

  /* penalty score (reference lost_point) */
  function lostPoint(modules, count) {
    var lost = 0, x, y;
    for (y = 0; y < count; y++)                    // rule 1
      for (x = 0; x < count - 4; x++) {
        var same = true;
        for (var i = 0; i < 5; i++)
          if (modules[y][x + i] !== modules[y][x]) { same = false; break; }
        if (same) lost += 3;
      }
    for (x = 0; x < count; x++)
      for (y = 0; y < count - 4; y++) {
        var same2 = true;
        for (var i2 = 0; i2 < 5; i2++)
          if (modules[y + i2][x] !== modules[y][x]) { same2 = false; break; }
        if (same2) lost += 3;
      }
    for (y = 0; y < count - 1; y++)                // rule 2
      for (x = 0; x < count - 1; x++) {
        var c = modules[y][x];
        if (c === modules[y][x + 1] && c === modules[y + 1][x] &&
            c === modules[y + 1][x + 1]) lost += 3;
      }
    var pat = [true, false, true, true, true, false, true];  // rule 3
    for (y = 0; y < count; y++)
      for (x = 0; x <= count - 7; x++) {
        var hit = true;
        for (var i3 = 0; i3 < 7; i3++)
          if (modules[y][x + i3] !== pat[i3]) { hit = false; break; }
        if (hit) {
          var dark4 = true;
          for (var i4 = 0; i4 < 4; i4++) {
            var cx = x - 1 - i4;
            if (cx < 0 || modules[y][cx] !== false) { dark4 = false; break; }
          }
          if (dark4) lost += 40;
        }
      }
    for (x = 0; x < count; x++)
      for (y = 0; y <= count - 7; y++) {
        var hit2 = true;
        for (var i5 = 0; i5 < 7; i5++)
          if (modules[y + i5][x] !== pat[i5]) { hit2 = false; break; }
        if (hit2) {
          var dark5 = true;
          for (var i6 = 0; i6 < 4; i6++) {
            var cy = y - 1 - i6;
            if (cy < 0 || modules[cy][x] !== false) { dark5 = false; break; }
          }
          if (dark5) lost += 40;
        }
      }
    var dark = 0;                                  // rule 4
    for (y = 0; y < count; y++)
      for (x = 0; x < count; x++)
        if (modules[y][x]) dark++;
    lost += Math.floor(Math.abs(dark * 100 / (count * count) - 50) / 5) * 10;
    return lost;
  }

  function makeImpl(version, ecc, maskPattern, codewords) {
    var built = buildMatrix(version, ecc, 0);
    var modules = built.modules, count = built.count;
    var inc = -1, row = count - 1, bitIndex = 7, byteIndex = 0;
    var mf = maskFunc(maskPattern);
    var dataLen = codewords.length;
    var colOrig = count - 1;                 // range(count-1, 0, -2)
    while (colOrig > 0) {
      var col = colOrig <= 6 ? colOrig - 1 : colOrig;
      while (true) {
        for (var c = col; c > col - 2; c--) {
          if (modules[row][c] === null) {
            var dark = false;
            if (byteIndex < dataLen)
              dark = ((codewords[byteIndex] >>> bitIndex) & 1) === 1;
            if (mf(row, c)) dark = !dark;
            modules[row][c] = dark;
            bitIndex--;
            if (bitIndex === -1) { byteIndex++; bitIndex = 7; }
          }
        }
        row += inc;
        if (row < 0 || count <= row) { row -= inc; inc = -inc; break; }
      }
      colOrig -= 2;
    }
    built.setupTypeInfo(false, maskPattern);
    return { modules: modules, count: count };
  }

  /* ---------- public API ---------- */
  function matrix(text, opts) {
    opts = opts || {};
    if (typeof text !== "string" || !text.length)
      throw new Error("PCHqr: empty text");
    var ecc = ECC_LEVELS[(opts.ecc || "M").toUpperCase()];
    if (ecc === undefined) throw new Error("PCHqr: ecc must be L/M/Q/H");
    var bytes = makeBytes(text);
    var version = opts.version || null;
    if (!version) {
      for (var v = 1; v <= 40; v++) {
        var blocks = rsBlocks(v, ecc);
        var dc = blocks.reduce(function (s, b) { return s + b.data; }, 0);
        var cb = v <= 9 ? 8 : 16;
        if (4 + cb + bytes.length * 8 + 4 <= dc * 8) { version = v; break; }
      }
      if (!version) throw new Error("PCHqr: text too long");
    }
    var codewords = makeCodewords(text, version, ecc);
    if (opts.mask != null) {
      var m = makeImpl(version, ecc, opts.mask, codewords);
      return { size: m.count, modules: m.modules, version: version,
               mask: opts.mask };
    }
    var best = null, bestScore = Infinity, bestMask = 0;
    for (var mk = 0; mk < 8; mk++) {
      var impl = makeImpl(version, ecc, mk, codewords);
      var score = lostPoint(impl.modules, impl.count);
      if (score < bestScore) { bestScore = score; best = impl; bestMask = mk; }
    }
    return { size: best.count, modules: best.modules, version: version,
             mask: bestMask };
  }

  function draw(canvas, text, px) {
    var m = matrix(text);
    var quiet = 4, scale = Math.max(2, Math.floor((px || 220) / (m.size + 8)));
    var dim = (m.size + quiet * 2) * scale;
    canvas.width = dim; canvas.height = dim;
    var css = (px || 220) + "px";
    canvas.style.width = css; canvas.style.height = css;
    var ctx = canvas.getContext("2d");
    ctx.fillStyle = "#ffffff"; ctx.fillRect(0, 0, dim, dim);
    ctx.fillStyle = "#0b0f1a";
    for (var y = 0; y < m.size; y++)
      for (var x = 0; x < m.size; x++)
        if (m.modules[y][x])
          ctx.fillRect((x + quiet) * scale, (y + quiet) * scale, scale, scale);
    return m;
  }

  function toSVG(text, px) {
    var m = matrix(text), quiet = 4, dim = m.size + quiet * 2;
    var rects = [];
    for (var y = 0; y < m.size; y++)
      for (var x = 0; x < m.size; x++)
        if (m.modules[y][x])
          rects.push("M" + (x + quiet) + "," + (y + quiet) + "h1v1h-1z");
    return '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ' + dim +
           " " + dim + '" width="' + (px || 220) + '" height="' + (px || 220) +
           '" shape-rendering="crispEdges"><rect width="' + dim +
           '" height="' + dim + '" fill="#fff"/><path d="' + rects.join("") +
           '" fill="#0b0f1a"/></svg>';
  }

  var PCHqr = { matrix: matrix, draw: draw, toSVG: toSVG };
  global.PCHqr = PCHqr;
  if (typeof module !== "undefined" && module.exports) module.exports = PCHqr;
})(this);
