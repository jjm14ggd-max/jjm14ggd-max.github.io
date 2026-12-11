/* 미니데이터 블로그 — 테마, 태그 필터, 코드 복사, 카드뉴스 라이트박스, 목차 하이라이트 */
(function () {
  "use strict";

  var root = document.documentElement;

  /* ── 테마 ─────────────────────────────────────── */
  function currentTheme() {
    var t = root.getAttribute("data-theme");
    if (t === "light" || t === "dark") return t;
    return window.matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
  }
  function applyTheme(t) {
    root.setAttribute("data-theme", t);
    try {
      localStorage.setItem("theme", t);
    } catch (e) {}
  }
  var toggle = document.querySelector(".theme-toggle");
  if (toggle) {
    toggle.addEventListener("click", function () {
      applyTheme(currentTheme() === "dark" ? "light" : "dark");
    });
  }

  /* ── 태그 필터 (홈) ───────────────────────────── */
  var chips = Array.prototype.slice.call(document.querySelectorAll("[data-filter]"));
  var cards = Array.prototype.slice.call(document.querySelectorAll("#cards .card"));
  var empty = document.getElementById("empty");

  function filter(tag, push) {
    var shown = 0;
    cards.forEach(function (card) {
      var tags = (card.getAttribute("data-tags") || "").split("|");
      var hit = tag === "all" || tags.indexOf(tag) !== -1;
      card.style.display = hit ? "" : "none";
      if (hit) shown++;
    });
    chips.forEach(function (c) {
      c.classList.toggle("on", c.getAttribute("data-filter") === tag);
    });
    if (empty) empty.hidden = shown !== 0;
    if (push && tag !== "all") {
      history.replaceState(null, "", "#tag=" + encodeURIComponent(tag));
    } else if (push) {
      history.replaceState(null, "", location.pathname);
    }
  }
  if (chips.length && cards.length) {
    chips.forEach(function (c) {
      c.addEventListener("click", function () {
        filter(c.getAttribute("data-filter"), true);
      });
    });
    var m = location.hash.match(/^#tag=(.+)$/);
    if (m) {
      var found = chips.filter(function (c) {
        return c.getAttribute("data-filter") === decodeURIComponent(m[1]);
      })[0];
      if (found) filter(found.getAttribute("data-filter"), false);
    }
  }

  /* ── 코드 복사 ────────────────────────────────── */
  document.querySelectorAll("[data-copy]").forEach(function (btn) {
    btn.addEventListener("click", function () {
      var box = btn.closest(".code");
      var code = box ? box.querySelector("code") : null;
      if (!code) return;
      var text = code.innerText;
      var done = function () {
        var old = btn.textContent;
        btn.textContent = "복사됨";
        btn.classList.add("done");
        setTimeout(function () {
          btn.textContent = old;
          btn.classList.remove("done");
        }, 1400);
      };
      if (navigator.clipboard && navigator.clipboard.writeText) {
        navigator.clipboard.writeText(text).then(done, function () {});
      } else {
        var ta = document.createElement("textarea");
        ta.value = text;
        document.body.appendChild(ta);
        ta.select();
        try {
          document.execCommand("copy");
          done();
        } catch (e) {}
        document.body.removeChild(ta);
      }
    });
  });

  /* ── 카드뉴스 라이트박스 ──────────────────────── */
  var shots = Array.prototype.slice.call(document.querySelectorAll(".shot"));
  var box = null;
  var index = 0;

  function openBox(i) {
    if (!shots.length) return;
    index = (i + shots.length) % shots.length;
    if (!box) {
      box = document.createElement("div");
      box.className = "lightbox";
      box.setAttribute("role", "dialog");
      box.setAttribute("aria-label", "카드뉴스");
      box.innerHTML =
        '<button class="lightbox-close" type="button" aria-label="닫기">×</button>' +
        '<img alt="">' +
        '<div class="lightbox-nav"><button type="button" data-prev>← 이전</button>' +
        '<button type="button" data-next>다음 →</button></div>';
      document.body.appendChild(box);
      box.addEventListener("click", function (e) {
        if (e.target === box) closeBox();
      });
      box.querySelector(".lightbox-close").addEventListener("click", closeBox);
      box.querySelector("[data-prev]").addEventListener("click", function (e) {
        e.stopPropagation();
        openBox(index - 1);
      });
      box.querySelector("[data-next]").addEventListener("click", function (e) {
        e.stopPropagation();
        openBox(index + 1);
      });
    }
    box.querySelector("img").src = shots[index].getAttribute("data-full");
    box.querySelector("img").alt = "카드뉴스 " + (index + 1);
    box.hidden = false;
    document.body.style.overflow = "hidden";
  }
  function closeBox() {
    if (!box) return;
    box.hidden = true;
    document.body.style.overflow = "";
  }
  shots.forEach(function (s, i) {
    s.addEventListener("click", function () {
      openBox(i);
    });
  });
  document.addEventListener("keydown", function (e) {
    if (!box || box.hidden) return;
    if (e.key === "Escape") closeBox();
    if (e.key === "ArrowLeft") openBox(index - 1);
    if (e.key === "ArrowRight") openBox(index + 1);
  });

  /* ── 읽기 진행 막대 + 목차 하이라이트 ─────────── */
  var body = document.querySelector(".post-body");
  if (body) {
    var bar = document.createElement("div");
    bar.className = "read-progress";
    document.body.appendChild(bar);

    var links = Array.prototype.slice.call(document.querySelectorAll(".toc a"));
    var targets = links
      .map(function (a) {
        var id = decodeURIComponent(a.getAttribute("href").slice(1));
        var el = document.getElementById(id);
        return el ? { a: a, el: el } : null;
      })
      .filter(Boolean);

    var tick = function () {
      var rect = body.getBoundingClientRect();
      var total = rect.height - window.innerHeight * 0.6;
      var done = Math.min(1, Math.max(0, (-rect.top + 80) / Math.max(total, 1)));
      bar.style.width = (done * 100).toFixed(1) + "%";

      var active = null;
      targets.forEach(function (t) {
        if (t.el.getBoundingClientRect().top <= 120) active = t;
      });
      links.forEach(function (a) {
        a.classList.remove("on");
      });
      if (active) active.a.classList.add("on");
    };
    tick();
    window.addEventListener("scroll", tick, { passive: true });
    window.addEventListener("resize", tick);
  }

  /* ── 커리어 노선도: 노선 필터 ─────────────────── */
  var rmMap = document.querySelector(".rm-map");
  if (rmMap) {
    document.querySelectorAll(".rm-filter").forEach(function (btn) {
      btn.addEventListener("click", function () {
        rmMap.setAttribute("data-focus", btn.getAttribute("data-focus"));
        document.querySelectorAll(".rm-filter").forEach(function (b) {
          b.classList.toggle("on", b === btn);
        });
      });
    });
  }
})();
