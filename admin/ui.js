window.MovieUI = (() => {
  const escapeHtml = (value) => String(value ?? "").replace(/[&<>"']/g, (character) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"
  })[character]);

  function posterFor(movie) {
    const palettes = {
      Action: ["#182c35", "#cd704e", "#f4ce81"],
      Adventure: ["#18332f", "#83a65d", "#e5d38c"],
      Animation: ["#382340", "#d681ae", "#ffd987"],
      Comedy: ["#34283d", "#dc8b56", "#f6d57e"],
      Documentary: ["#25333a", "#7098a5", "#e0d9b6"],
      Drama: ["#25283d", "#7789bd", "#d8c6ad"],
      Horror: ["#211a29", "#9d3e53", "#c99366"],
      Romance: ["#392333", "#cd7896", "#f1c79b"],
      "Sci-Fi": ["#1c243d", "#6a72bd", "#9bebed"],
      Thriller: ["#202633", "#8e614e", "#e1c27d"]
    };
    const genres = movie.genres || [movie.genre];
    const [base, glow, accent] = palettes[genres[0]] || ["#242638", "#8583bc", "#d4df91"];
    const words = String(movie.title).split(/\s+/);
    const titleLines = [];
    let line = "";
    for (const word of words) {
      if (line && `${line} ${word}`.length > 17) {
        titleLines.push(line);
        line = word;
      } else {
        line = line ? `${line} ${word}` : word;
      }
    }
    if (line) titleLines.push(line);
    const titleSvg = titleLines.slice(0, 2).map((part, index) =>
      `<tspan x="300" dy="${index === 0 ? 0 : 52}">${escapeHtml(part)}</tspan>`
    ).join("");
    const svg = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 600 780">
      <defs>
        <linearGradient id="backdrop" x1="0" y1="0" x2="1" y2="1"><stop stop-color="${base}"/><stop offset="1" stop-color="#11131b"/></linearGradient>
        <radialGradient id="light"><stop stop-color="${glow}" stop-opacity=".85"/><stop offset="1" stop-color="${glow}" stop-opacity="0"/></radialGradient>
        <linearGradient id="fade" x1="0" y1="0" x2="0" y2="1"><stop stop-color="#101116" stop-opacity="0"/><stop offset="1" stop-color="#101116" stop-opacity=".96"/></linearGradient>
      </defs>
      <rect width="600" height="780" fill="url(#backdrop)"/>
      <circle cx="390" cy="285" r="290" fill="url(#light)"/>
      <circle cx="390" cy="285" r="145" fill="none" stroke="${accent}" stroke-opacity=".22" stroke-width="2"/>
      <circle cx="390" cy="285" r="188" fill="none" stroke="${accent}" stroke-opacity=".12"/>
      <path d="M0 500 190 320l110 130 140-210 160 190v350H0z" fill="#12151d" fill-opacity=".52"/>
      <path d="M0 590 160 460l126 140 118-150 196 160v170H0z" fill="${base}" fill-opacity=".8"/>
      <path d="M0 0h600v780H0z" fill="url(#fade)"/>
      <text x="35" y="52" fill="${accent}" font-family="Arial,sans-serif" font-size="15" font-weight="700" letter-spacing="4">MASTER OF MOVIE</text>
      <text x="300" y="630" fill="#fff" font-family="Arial,sans-serif" font-size="43" font-weight="700" text-anchor="middle">${titleSvg}</text>
      <text x="300" y="720" fill="${accent}" font-family="Arial,sans-serif" font-size="15" font-weight="700" letter-spacing="3" text-anchor="middle">${escapeHtml(genres.join(" · ").toUpperCase())} · ${escapeHtml(movie.year)}</text>
    </svg>`;
    return `data:image/svg+xml;charset=UTF-8,${encodeURIComponent(svg)}`;
  }

  const configuredApiUrl = document.querySelector('meta[name="movie-api-url"]')?.content.trim();
  const localDevPorts = new Set(["5500", "5501", "5502", "5503", "8080"]);
  const apiBase = configuredApiUrl
    ? configuredApiUrl.replace(/\/+$/, "")
    : localDevPorts.has(location.port)
      ? `${location.protocol}//127.0.0.1:8000`
      : location.origin;
  const mediaUrl = (url) => url?.startsWith("/uploads/") ? `${apiBase}${url}` : url;

  return {
    escapeHtml,
    posterFor,
    apiBase,
    mediaUrl,
    showToast(message) {
      const toast = document.querySelector("#toast");
      if (!toast) return;
      toast.textContent = message;
      toast.classList.add("show");
      clearTimeout(window.movieToastTimer);
      window.movieToastTimer = setTimeout(() => toast.classList.remove("show"), 2800);
    }
  };
})();
