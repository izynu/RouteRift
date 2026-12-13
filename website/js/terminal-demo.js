/* RouteRift site — animated terminal preview.
   The transcript is illustrative sample output; it is labelled as such in
   the markup and never presented as a live system status. */
(function () {
  "use strict";

  var prefersReduced =
    window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;

  var transcript = [
    { t: "prompt", s: "$ " },
    { t: "cmd", s: "routerift\n" },
    { t: "info", s: "ROUTERIFT :: CIRCUIT ROTATION\n" },
    { t: "dim", s: "[01/05] Checking Tor service .......... " },
    { t: "ok", s: "DONE\n" },
    { t: "dim", s: "[02/05] Authenticating ControlPort .... " },
    { t: "ok", s: "DONE\n" },
    { t: "dim", s: "[03/05] Requesting NEWNYM ............. " },
    { t: "ok", s: "DONE\n" },
    { t: "dim", s: "[04/05] Waiting for new circuit ....... " },
    { t: "ok", s: "DONE\n" },
    { t: "dim", s: "[05/05] Verifying exit IP ............. " },
    { t: "ok", s: "DONE\n" },
    { t: "dim", s: "\nElapsed Time : 00:07.92\n" },
    { t: "info", s: "Status       : SUCCESS\n" },
    { t: "dim", s: "Previous IP  : 192.42.116.46\n" },
    { t: "dim", s: "Current IP   : 185.220.101.34\n" },
    { t: "prompt", s: "$ " }
  ];

  var el = document.getElementById("terminal-body");
  if (!el) return;

  if (prefersReduced) {
    transcript.forEach(function (seg) {
      var span = document.createElement("span");
      span.className = seg.t;
      span.textContent = seg.s;
      el.appendChild(span);
    });
    var cur = document.createElement("span");
    cur.className = "cursor";
    el.appendChild(cur);
    return;
  }

  var i = 0;
  var j = 0;
  function tick() {
    if (i >= transcript.length) {
      var c = document.createElement("span");
      c.className = "cursor";
      el.appendChild(c);
      return;
    }
    var seg = transcript[i];
    if (j === 0) {
      var span = document.createElement("span");
      span.className = seg.t;
      span.id = "seg-" + i;
      el.appendChild(span);
    }
    var node = document.getElementById("seg-" + i);
    j++;
    node.textContent = seg.s.slice(0, j);
    if (j >= seg.s.length) {
      i++;
      j = 0;
      setTimeout(tick, seg.t === "cmd" ? 400 : 90);
    } else {
      setTimeout(tick, seg.t === "cmd" ? 55 : 12);
    }
  }
  var start = function () { setTimeout(tick, 500); };
  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", start);
  } else {
    start();
  }
})();
