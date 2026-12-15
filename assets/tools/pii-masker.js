/* 미니데이터 — 개인정보 마스킹(TDM)·정규식 테스트기 (/tools/pii-masker/)
 * 주민번호·카드·전화·이메일 등을 탐지해 마스킹/가명처리한다.
 * 모든 처리는 브라우저 메모리에서만. 입력은 어디로도 전송·저장되지 않는다.
 * window.MiniDataPII 로 detect/mask/sha256Hex 를 노출한다(테스트용).
 */
(function () {
  "use strict";

  /* ────────────────────────────────────────────────────────────
   * SHA-256 (가명 토큰용, 외부 의존 없이 동작)
   * ──────────────────────────────────────────────────────────── */
  var K = [
    0x428a2f98, 0x71374491, 0xb5c0fbcf, 0xe9b5dba5, 0x3956c25b, 0x59f111f1, 0x923f82a4, 0xab1c5ed5,
    0xd807aa98, 0x12835b01, 0x243185be, 0x550c7dc3, 0x72be5d74, 0x80deb1fe, 0x9bdc06a7, 0xc19bf174,
    0xe49b69c1, 0xefbe4786, 0x0fc19dc6, 0x240ca1cc, 0x2de92c6f, 0x4a7484aa, 0x5cb0a9dc, 0x76f988da,
    0x983e5152, 0xa831c66d, 0xb00327c8, 0xbf597fc7, 0xc6e00bf3, 0xd5a79147, 0x06ca6351, 0x14292967,
    0x27b70a85, 0x2e1b2138, 0x4d2c6dfc, 0x53380d13, 0x650a7354, 0x766a0abb, 0x81c2c92e, 0x92722c85,
    0xa2bfe8a1, 0xa81a664b, 0xc24b8b70, 0xc76c51a3, 0xd192e819, 0xd6990624, 0xf40e3585, 0x106aa070,
    0x19a4c116, 0x1e376c08, 0x2748774c, 0x34b0bcb5, 0x391c0cb3, 0x4ed8aa4a, 0x5b9cca4f, 0x682e6ff3,
    0x748f82ee, 0x78a5636f, 0x84c87814, 0x8cc70208, 0x90befffa, 0xa4506ceb, 0xbef9a3f7, 0xc67178f2
  ];

  function rotr(x, n) {
    return (x >>> n) | (x << (32 - n));
  }

  function utf8Bytes(str) {
    var out = [];
    for (var i = 0; i < str.length; i++) {
      var c = str.charCodeAt(i);
      if (c < 0x80) out.push(c);
      else if (c < 0x800) out.push(0xc0 | (c >> 6), 0x80 | (c & 63));
      else if (c >= 0xd800 && c < 0xdc00 && i + 1 < str.length) {
        var c2 = str.charCodeAt(i + 1);
        var cp = 0x10000 + ((c - 0xd800) << 10) + (c2 - 0xdc00);
        out.push(0xf0 | (cp >> 18), 0x80 | ((cp >> 12) & 63), 0x80 | ((cp >> 6) & 63), 0x80 | (cp & 63));
        i++;
      } else out.push(0xe0 | (c >> 12), 0x80 | ((c >> 6) & 63), 0x80 | (c & 63));
    }
    return out;
  }

  function sha256Hex(str) {
    var bytes = utf8Bytes(str);
    var bitLen = bytes.length * 8;
    bytes.push(0x80);
    while (bytes.length % 64 !== 56) bytes.push(0);
    var hi = Math.floor(bitLen / 4294967296);
    var lo = bitLen >>> 0;
    bytes.push((hi >>> 24) & 255, (hi >>> 16) & 255, (hi >>> 8) & 255, hi & 255);
    bytes.push((lo >>> 24) & 255, (lo >>> 16) & 255, (lo >>> 8) & 255, lo & 255);

    var H = [0x6a09e667, 0xbb67ae85, 0x3c6ef372, 0xa54ff53a, 0x510e527f, 0x9b05688c, 0x1f83d9ab, 0x5be0cd19];
    var w = new Array(64);
    for (var off = 0; off < bytes.length; off += 64) {
      var i;
      for (i = 0; i < 16; i++) {
        w[i] = ((bytes[off + i * 4] << 24) | (bytes[off + i * 4 + 1] << 16) | (bytes[off + i * 4 + 2] << 8) | bytes[off + i * 4 + 3]) | 0;
      }
      for (i = 16; i < 64; i++) {
        var s0 = rotr(w[i - 15], 7) ^ rotr(w[i - 15], 18) ^ (w[i - 15] >>> 3);
        var s1 = rotr(w[i - 2], 17) ^ rotr(w[i - 2], 19) ^ (w[i - 2] >>> 10);
        w[i] = (w[i - 16] + s0 + w[i - 7] + s1) | 0;
      }
      var a = H[0], b = H[1], c = H[2], d = H[3], e = H[4], f = H[5], g = H[6], h = H[7];
      for (i = 0; i < 64; i++) {
        var S1 = rotr(e, 6) ^ rotr(e, 11) ^ rotr(e, 25);
        var ch = (e & f) ^ (~e & g);
        var t1 = (h + S1 + ch + K[i] + w[i]) | 0;
        var S0 = rotr(a, 2) ^ rotr(a, 13) ^ rotr(a, 22);
        var maj = (a & b) ^ (a & c) ^ (b & c);
        var t2 = (S0 + maj) | 0;
        h = g; g = f; f = e; e = (d + t1) | 0;
        d = c; c = b; b = a; a = (t1 + t2) | 0;
      }
      H[0] = (H[0] + a) | 0; H[1] = (H[1] + b) | 0; H[2] = (H[2] + c) | 0; H[3] = (H[3] + d) | 0;
      H[4] = (H[4] + e) | 0; H[5] = (H[5] + f) | 0; H[6] = (H[6] + g) | 0; H[7] = (H[7] + h) | 0;
    }
    var out = "";
    for (var k = 0; k < 8; k++) out += ("00000000" + (H[k] >>> 0).toString(16)).slice(-8);
    return out;
  }

  /* ────────────────────────────────────────────────────────────
   * 검증기 (오탐 줄이기)
   * ──────────────────────────────────────────────────────────── */
  function onlyDigits(s) {
    return s.replace(/[^0-9]/g, "");
  }

  /* 주민등록번호 체크섬: 2,3,4,5,6,7,8,9,2,3,4,5 가중치 */
  function rrnValid(s) {
    var d = onlyDigits(s);
    if (d.length !== 13) return false;
    var w = [2, 3, 4, 5, 6, 7, 8, 9, 2, 3, 4, 5];
    var sum = 0;
    for (var i = 0; i < 12; i++) sum += Number(d.charAt(i)) * w[i];
    var check = (11 - (sum % 11)) % 10;
    return check === Number(d.charAt(12));
  }

  /* 카드번호 Luhn */
  function luhnValid(s) {
    var d = onlyDigits(s);
    if (d.length < 13 || d.length > 19) return false;
    var sum = 0;
    var alt = false;
    for (var i = d.length - 1; i >= 0; i--) {
      var n = Number(d.charAt(i));
      if (alt) {
        n *= 2;
        if (n > 9) n -= 9;
      }
      sum += n;
      alt = !alt;
    }
    return sum % 10 === 0;
  }

  /* 사업자등록번호 체크섬 */
  function bizValid(s) {
    var d = onlyDigits(s);
    if (d.length !== 10) return false;
    var w = [1, 3, 7, 1, 3, 7, 1, 3, 5];
    var sum = 0;
    for (var i = 0; i < 9; i++) sum += Number(d.charAt(i)) * w[i];
    sum += Math.floor((Number(d.charAt(8)) * 5) / 10);
    return (10 - (sum % 10)) % 10 === Number(d.charAt(9));
  }

  function ipValid(s) {
    var p = s.split(".");
    if (p.length !== 4) return false;
    return p.every(function (x) {
      if (x === "") return false;
      var n = Number(x);
      return n >= 0 && n <= 255 && String(n) === x.replace(/^0+(?=\d)/, "");
    });
  }

  /* ────────────────────────────────────────────────────────────
   * 패턴 + 마스킹 규칙
   * ──────────────────────────────────────────────────────────── */
  var PATTERNS = [
    {
      key: "rrn",
      label: "주민등록번호",
      risk: "high",
      re: /\b\d{6}[-\s]?\d{7}\b/g,
      validate: rrnValid,
      invalidLabel: "체크섬 불일치(오탐 가능)",
      partial: function (v) {
        var d = onlyDigits(v);
        var sep = /-/.test(v) ? "-" : / /.test(v) ? " " : "";
        return d.slice(0, 6) + sep + d.charAt(6) + "******";
      }
    },
    {
      key: "card",
      label: "카드번호",
      risk: "high",
      re: /\b(?:\d{4}[-\s]?){3}\d{4}\b|\b\d{4}[-\s]\d{6}[-\s]\d{5}\b/g,
      validate: luhnValid,
      invalidLabel: "Luhn 불일치(오탐 가능)",
      partial: function (v) {
        var d = onlyDigits(v);
        return d.slice(0, 4) + "-****-****-" + d.slice(-4);
      }
    },
    {
      key: "passport",
      label: "여권번호",
      risk: "high",
      re: /\b[MSRODmsrod]\d{8}\b/g,
      partial: function (v) {
        return v.charAt(0) + "****" + v.slice(-4);
      }
    },
    {
      key: "bizno",
      label: "사업자등록번호",
      risk: "mid",
      re: /\b\d{3}-\d{2}-\d{5}\b/g,
      validate: bizValid,
      invalidLabel: "체크섬 불일치(오탐 가능)",
      partial: function (v) {
        return v.slice(0, 3) + "-**-*****";
      }
    },
    {
      key: "mobile",
      label: "휴대전화",
      risk: "mid",
      re: /\b01[016789][-\s]?\d{3,4}[-\s]?\d{4}\b/g,
      partial: function (v) {
        var d = onlyDigits(v);
        return d.slice(0, 3) + "-****-" + d.slice(-4);
      }
    },
    {
      key: "tel",
      label: "일반전화",
      risk: "low",
      re: /\b0(?:2|[3-6][1-5]|70)[-\s]?\d{3,4}[-\s]?\d{4}\b/g,
      partial: function (v) {
        var d = onlyDigits(v);
        return d.slice(0, 2) + "-***-" + d.slice(-4);
      }
    },
    {
      key: "account",
      label: "계좌번호",
      risk: "mid",
      re: /\b\d{3,6}-\d{2,6}-\d{3,8}\b/g,
      partial: function (v) {
        var parts = v.split("-");
        return parts[0] + "-" + new Array(parts[1].length + 1).join("*") + "-" + new Array(parts[2].length + 1).join("*");
      }
    },
    {
      key: "email",
      label: "이메일",
      risk: "mid",
      re: /[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}/g,
      partial: function (v) {
        var at = v.indexOf("@");
        var local = v.slice(0, at);
        var domain = v.slice(at + 1);
        var tld = domain.slice(domain.lastIndexOf("."));
        return local.slice(0, 2) + "***@" + "***" + tld;
      }
    },
    {
      key: "ip",
      label: "IP 주소",
      risk: "low",
      re: /\b(?:\d{1,3}\.){3}\d{1,3}\b/g,
      validate: ipValid,
      invalidLabel: "옥텟 범위 초과",
      partial: function (v) {
        var p = v.split(".");
        return p[0] + "." + p[1] + ".***.***";
      }
    },
    {
      key: "name",
      label: "이름(문맥 기반)",
      risk: "mid",
      re: /\b(?:name|user|customer|성명|이름|고객명|수령인|예금주|대표자|작성자|담당자)\s*[:=]\s*[가-힣]{2,4}/g,
      partial: function (v) {
        var m = v.match(/[가-힣]{2,4}$/);
        if (!m) return v;
        var name = m[0];
        var head = v.slice(0, v.length - name.length);
        return head + name.charAt(0) + new Array(name.length).join("*");
      }
    }
  ];

  var RISK_LABEL = { high: "고위험", mid: "중간", low: "낮음" };
  var TOKEN_PREFIX = { rrn: "RRN", card: "CARD", passport: "PSPT", bizno: "BIZ", mobile: "MOB", tel: "TEL", account: "ACCT", email: "EML", ip: "IP", name: "NAME" };

  function normalize(key, value) {
    if (key === "email") return value.toLowerCase().trim();
    if (key === "name") return value.trim();
    return onlyDigits(value) || value.trim();
  }

  /* 탐지: 우선순위 순으로 스캔하며 겹치는 구간은 버린다 */
  function detect(text, enabled) {
    var found = [];
    var taken = [];
    PATTERNS.forEach(function (p) {
      if (enabled.indexOf(p.key) === -1) return;
      p.re.lastIndex = 0;
      var m;
      while ((m = p.re.exec(text)) !== null) {
        var value = m[0];
        if (!value) {
          p.re.lastIndex++;
          continue;
        }
        var start = m.index;
        var end = start + value.length;
        var overlap = false;
        for (var i = 0; i < taken.length; i++) {
          if (start < taken[i].end && end > taken[i].start) {
            overlap = true;
            break;
          }
        }
        if (overlap) continue;
        var ok = p.validate ? p.validate(value) : true;
        taken.push({ start: start, end: end });
        found.push({
          key: p.key,
          label: p.label,
          risk: p.risk,
          start: start,
          end: end,
          value: value,
          valid: ok,
          invalidLabel: p.invalidLabel || ""
        });
      }
    });
    found.sort(function (a, b) {
      return a.start - b.start;
    });
    return found;
  }

  function maskValue(item, mode, salt) {
    var p = null;
    for (var i = 0; i < PATTERNS.length; i++) if (PATTERNS[i].key === item.key) p = PATTERNS[i];
    if (mode === "full") {
      /* 이름은 앞의 문맥 키워드(name=, 성명: …)를 남기고 이름만 가린다 */
      if (item.key === "name") {
        var nm = item.value.match(/[가-힣]{2,4}$/);
        if (nm) {
          return item.value.slice(0, item.value.length - nm[0].length) + new Array(nm[0].length + 1).join("*");
        }
      }
      return item.value.replace(/[0-9A-Za-z가-힣]/g, "*");
    }
    if (mode === "token") {
      /* 이름은 문맥 키워드를 남기고 이름 값만 토큰화한다(같은 사람 → 같은 토큰) */
      if (item.key === "name") {
        var nm = item.value.match(/[가-힣]{2,4}$/);
        if (nm) {
          var th = sha256Hex((salt || "") + ":name:" + nm[0]).slice(0, 10);
          return item.value.slice(0, item.value.length - nm[0].length) + "NAME_" + th;
        }
      }
      var h = sha256Hex((salt || "") + ":" + normalize(item.key, item.value)).slice(0, 10);
      return (TOKEN_PREFIX[item.key] || "PII") + "_" + h;
    }
    return p && p.partial ? p.partial(item.value) : item.value.replace(/[0-9A-Za-z가-힣]/g, "*");
  }

  function mask(text, mode, enabled, salt) {
    var items = detect(text, enabled);
    var out = "";
    var cursor = 0;
    items.forEach(function (it) {
      out += text.slice(cursor, it.start);
      out += maskValue(it, mode, salt);
      cursor = it.end;
    });
    out += text.slice(cursor);

    var byType = {};
    items.forEach(function (it) {
      if (!byType[it.key]) {
        byType[it.key] = { key: it.key, label: it.label, risk: it.risk, count: 0, samples: [], invalid: 0 };
      }
      var t = byType[it.key];
      t.count++;
      if (!it.valid) t.invalid++;
      if (t.samples.length < 2) t.samples.push(maskValue(it, mode, salt));
    });
    var types = Object.keys(byType).map(function (k) {
      return byType[k];
    });
    types.sort(function (a, b) {
      var order = { high: 0, mid: 1, low: 2 };
      if (order[a.risk] !== order[b.risk]) return order[a.risk] - order[b.risk];
      return b.count - a.count;
    });

    return {
      input: text,
      output: out,
      items: items,
      types: types,
      total: items.length,
      high: items.filter(function (i) {
        return i.risk === "high" && i.valid;
      }).length,
      invalid: items.filter(function (i) {
        return !i.valid;
      }).length
    };
  }

  window.MiniDataPII = {
    detect: detect,
    mask: mask,
    sha256Hex: sha256Hex,
    PATTERNS: PATTERNS,
    rrnValid: rrnValid,
    luhnValid: luhnValid,
    bizValid: bizValid
  };

  /* ────────────────────────────────────────────────────────────
   * 화면
   * ──────────────────────────────────────────────────────────── */

  var SAMPLE = [
    "-- 2026-12-15 09:12:44 [order-api] 주문 생성 실패",
    "-- (아래 값은 모두 예시용으로 만든 번호입니다)",
    "user=김민수(900101-1234568) phone=010-2345-6789 email=minsoo.kim@gmail.com",
    "card=4111-1111-1111-1111 exp=12/28 biz=123-45-67891",
    "account=110-123-456789 ip=203.241.12.88 passport=M12345678",
    "name=김민수 addr=서울시 송파구",
    "",
    "-- 재시도 로그",
    "user=이서연 phone=010 9876 5432 card=1234-5678-9012-3456 (Luhn 실패 예시)",
    "email=seoyeon.lee@naver.com biz=999-88-77777"
  ].join("\n");

  var DEFAULT_PATTERNS = ["rrn", "card", "passport", "bizno", "mobile", "tel", "account", "email", "ip", "name"];

  function $(id) {
    return document.getElementById(id);
  }

  function esc(s) {
    return String(s)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function enabledKeys() {
    var out = [];
    var boxes = document.querySelectorAll(".pii-pat");
    for (var i = 0; i < boxes.length; i++) if (boxes[i].checked) out.push(boxes[i].getAttribute("data-key"));
    return out;
  }

  function copyText(text, btn) {
    var done = function () {
      if (!btn) return;
      var old = btn.textContent;
      btn.textContent = "복사됨 ✓";
      setTimeout(function () {
        btn.textContent = old;
      }, 1400);
    };
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(text).then(done, function () {
        fallbackCopy(text, done);
      });
    } else fallbackCopy(text, done);
  }

  function fallbackCopy(text, done) {
    var ta = document.createElement("textarea");
    ta.value = text;
    ta.setAttribute("readonly", "");
    ta.style.position = "fixed";
    ta.style.opacity = "0";
    document.body.appendChild(ta);
    ta.select();
    try {
      document.execCommand("copy");
      done();
    } catch (e) {}
    document.body.removeChild(ta);
  }

  function render(res, mode) {
    var maskOut = $("pii-masked");
    var stats = $("pii-stats");
    var table = $("pii-table");
    if (!maskOut || !stats || !table) return;

    maskOut.textContent = res.output;

    if (res.total === 0) {
      stats.innerHTML =
        '<div class="score"><div class="grade g-a">0</div><div class="score-text"><b>검출된 개인정보 패턴이 없습니다</b><span>아래 유형을 더 켜 보거나, 정규식으로 잡히지 않는 형태(주소·차량번호 등)는 사람이 한 번 더 확인하세요.</span></div></div>';
      table.innerHTML = "";
      return;
    }

    var grade = res.high > 0 ? "D" : res.items.length > 0 ? "C" : "A";
    var msg = res.high > 0 ? "고위험 개인정보 " + res.high + "건 — 마스킹 없이 외부로 내보내면 안 됩니다" : "개인정보 " + res.total + "건 — 목적에 따라 마스킹이 필요합니다";
    var html = '<div class="score"><div class="grade g-' + grade.toLowerCase() + '">' + res.total + "</div>";
    html += '<div class="score-text"><b>' + esc(msg) + "</b><span>유형 " + res.types.length + "종";
    if (res.invalid) html += " · 검증 실패 " + res.invalid + "건(오탐 가능)";
    html += "</span></div></div>";
    html += '<div class="counts">';
    res.types.forEach(function (t) {
      var cls = t.risk === "high" ? "sev-critical" : t.risk === "mid" ? "sev-warn" : "sev-info";
      html += '<span class="sev ' + cls + '">' + esc(t.label) + " " + t.count + "</span>";
    });
    html += "</div>";
    stats.innerHTML = html;

    var trs = "";
    res.types.forEach(function (t) {
      trs += "<tr><td>" + esc(t.label) + '</td><td><span class="sev ' + (t.risk === "high" ? "sev-critical" : t.risk === "mid" ? "sev-warn" : "sev-info") + '">' + RISK_LABEL[t.risk] + "</span></td>";
      trs += '<td class="num">' + t.count + "</td><td class=\"mono\">" + esc(t.samples.join(" · ")) + "</td>";
      trs += "<td>" + (t.invalid ? '<span class="sev sev-info">' + t.invalid + "건 검증 실패</span>" : '<span class="sev sev-ok">형식 검증 통과</span>') + "</td></tr>";
    });
    table.innerHTML =
      '<div class="tbl-wrap"><table class="tbl"><thead><tr><th>유형</th><th>위험도</th><th class="num">건수</th><th>마스킹 예시</th><th>검증</th></tr></thead><tbody>' + trs + "</tbody></table></div>";
  }

  function currentMode() {
    var m = $("pii-mode");
    return m ? m.value : "partial";
  }

  var timer = null;
  function schedule() {
    clearTimeout(timer);
    timer = setTimeout(run, 260);
  }

  function run() {
    var input = $("pii-in");
    if (!input) return;
    var saltEl = $("pii-salt");
    var salt = saltEl ? saltEl.value : "";
    var res;
    try {
      res = mask(input.value, currentMode(), enabledKeys(), salt);
    } catch (e) {
      return;
    }
    render(res, currentMode());
  }

  function init() {
    var input = $("pii-in");
    if (!input) return;
    if (!input.value.trim()) input.value = SAMPLE;

    input.addEventListener("input", schedule);
    Array.prototype.forEach.call(document.querySelectorAll(".pii-pat"), function (b) {
      b.addEventListener("change", schedule);
    });
    var mode = $("pii-mode");
    if (mode)
      mode.addEventListener("change", function () {
        var saltWrap = $("pii-salt-wrap");
        if (saltWrap) saltWrap.hidden = mode.value !== "token";
        run();
      });
    var salt = $("pii-salt");
    if (salt) salt.addEventListener("input", schedule);

    var btnSample = $("pii-sample");
    if (btnSample)
      btnSample.addEventListener("click", function () {
        input.value = SAMPLE;
        run();
      });
    var btnClear = $("pii-clear");
    if (btnClear)
      btnClear.addEventListener("click", function () {
        input.value = "";
        run();
        input.focus();
      });
    var btnCopy = $("pii-copy");
    if (btnCopy)
      btnCopy.addEventListener("click", function () {
        copyText($("pii-masked").textContent || "", btnCopy);
      });
    var btnDl = $("pii-download");
    if (btnDl)
      btnDl.addEventListener("click", function () {
        var blob = new Blob([$("pii-masked").textContent || ""], { type: "text/plain;charset=utf-8" });
        var a = document.createElement("a");
        a.href = URL.createObjectURL(blob);
        a.download = "masked.txt";
        document.body.appendChild(a);
        a.click();
        setTimeout(function () {
          URL.revokeObjectURL(a.href);
          document.body.removeChild(a);
        }, 1000);
      });

    var saltWrap = $("pii-salt-wrap");
    if (saltWrap) saltWrap.hidden = currentMode() !== "token";

    run();
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", init);
  } else {
    init();
  }
})();
