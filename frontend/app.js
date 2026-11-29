const { escapeHtml, posterFor, mediaUrl, apiBase, showToast } = window.MovieUI;
const customerTokenKey = "masterOfMovie.customerToken";
const catalog = { movies: [], activeGenre: "All", loading: false };
let customer = null;
let presenceTimer = 0;
let pageRefreshTimer = 0;

async function apiRequest(path, options = {}) {
  const headers = { ...options.headers };
  if (options.body && !(options.body instanceof Blob)) headers["Content-Type"] = "application/json";
  const token = sessionStorage.getItem(customerTokenKey);
  if (token) headers.Authorization = `Bearer ${token}`;
  let response;
  try {
    response = await fetch(`${apiBase}${path}`, { ...options, headers });
  } catch {
    throw new Error(`The API server is unavailable (${apiBase}). Start server/app.py and check the movie-api-url setting.`);
  }
  const result = await response.json().catch(() => ({}));
  if (!response.ok) {
    const error = new Error(result.error || `The request failed (${response.status}).`);
    error.status = response.status;
    throw error;
  }
  return result;
}

function setStatus(message) {
  const status = document.querySelector("#customer-status");
  if (status) status.textContent = message;
}

function showApiMessage(message, retry) {
  const element = document.querySelector("#api-message");
  if (!element) return;
  element.classList.remove("hidden");
  element.replaceChildren(document.createTextNode(message));
  if (retry) {
    const button = document.createElement("button");
    button.className = "text-button";
    button.type = "button";
    button.textContent = "Retry";
    button.addEventListener("click", loadMovies);
    element.append(" ", button);
  }
}

function renderCatalog() {
  const grid = document.querySelector("#movie-grid");
  if (!grid) return;
  const genreFilters = document.querySelector("#genre-filters");
  const search = document.querySelector("#movie-search").value.trim().toLocaleLowerCase();
  const sort = document.querySelector("#movie-sort").value;
  const genres = ["All", ...new Set(catalog.movies.flatMap((movie) => movie.genres || [movie.genre]).filter(Boolean))];
  if (!genres.includes(catalog.activeGenre)) catalog.activeGenre = "All";

  genreFilters.innerHTML = genres.map((genre) =>
    `<button class="filter-chip${genre === catalog.activeGenre ? " active" : ""}" type="button" data-genre="${escapeHtml(genre)}">${escapeHtml(genre)}</button>`
  ).join("");
  const filtered = catalog.movies.filter((movie) =>
    (catalog.activeGenre === "All" || (movie.genres || [movie.genre]).includes(catalog.activeGenre))
    && `${movie.title} ${(movie.genres || [movie.genre]).join(" ")} ${movie.description}`.toLocaleLowerCase().includes(search)
  );
  if (sort === "newest") filtered.sort((a, b) => Number(b.year) - Number(a.year));
  if (sort === "az") filtered.sort((a, b) => a.title.localeCompare(b.title));
  if (sort === "popular") filtered.sort((a, b) => Number(b.rating) - Number(a.rating));

  document.querySelector("#results-count").textContent = `${filtered.length} ${filtered.length === 1 ? "movie" : "movies"}`;
  document.querySelector("#hero-movie-count").textContent = String(catalog.movies.length).padStart(2, "0");
  document.querySelector("#empty-state").classList.toggle("hidden", filtered.length > 0);
  grid.innerHTML = filtered.map((movie) => `
    <article class="movie-card">
      <div class="poster-wrap">
        <img class="movie-poster" src="${escapeHtml(mediaUrl(movie.image) || posterFor(movie))}" alt="Poster for ${escapeHtml(movie.title)}" loading="lazy">
        <span class="poster-shade"></span>
        ${movie.featured ? '<span class="poster-tag">FEATURED</span>' : ""}
        <span class="poster-rating"><span>★</span>${escapeHtml(movie.rating)}</span>
      </div>
      <div class="movie-info">
        <div class="movie-meta"><span class="genre-label">${escapeHtml((movie.genres || [movie.genre]).join(" · "))}</span><span>${escapeHtml(movie.year)}</span></div>
        <h3 class="movie-title" title="${escapeHtml(movie.title)}">${escapeHtml(movie.title)}</h3>
        <p class="movie-description">${escapeHtml(movie.description)}</p>
        <div class="movie-bottom">
          <span class="movie-duration">${movie.contentType === "series" ? "Series" : `Movie · ${Math.floor(Number(movie.duration) / 60)}h ${Number(movie.duration) % 60}m`}</span>
          <div class="movie-card-actions">
            ${movie.trailerUrl ? `<button class="order-button trailer-button" type="button" data-trailer-id="${escapeHtml(movie.id)}">Trailer ▶</button>` : ""}
            <a class="order-button" href="./booking.html?movie=${encodeURIComponent(movie.id)}">Book →</a>
          </div>
        </div>
      </div>
    </article>
  `).join("");
}

async function loadMovies() {
  if (catalog.loading) return;
  catalog.loading = true;
  try {
    const result = await apiRequest("/api/movies");
    catalog.movies = result.movies;
    document.querySelector("#api-message")?.classList.add("hidden");
    renderCatalog();
    renderBookingMovie();
  } catch (error) {
    showApiMessage(error.message, true);
    setStatus(error.message);
  } finally {
    catalog.loading = false;
  }
}

function setAuthMode(mode) {
  const registering = mode === "register";
  document.querySelectorAll("[data-auth-mode]").forEach((button) => {
    button.classList.toggle("active", button.dataset.authMode === mode);
  });
  const nameLabel = document.querySelector("#auth-name-label");
  const phoneLabel = document.querySelector("#auth-phone-label");
  if (!nameLabel || !phoneLabel) return;
  nameLabel.classList.toggle("hidden", !registering);
  phoneLabel.classList.toggle("hidden", !registering);
  nameLabel.querySelector("input").required = registering;
  phoneLabel.querySelector("input").required = registering;
  document.querySelector("#auth-title").textContent = registering ? "Create your account." : "Sign in to your account.";
  document.querySelector("#auth-description").textContent = registering
    ? "Create an account to book movies and get support."
    : "Sign in to book movies, check your bookings and contact support.";
  document.querySelector('#customer-auth-form [type="submit"]').innerHTML =
    `${registering ? "Create account" : "Sign in"} <span aria-hidden="true">→</span>`;
}

function updateCustomerProfile() {
  const avatar = document.querySelector("#customer-avatar");
  if (!customer || !avatar) return;
  document.querySelector("#customer-name").textContent = customer.name;
  document.querySelector("#customer-email").textContent = customer.email;
  avatar.textContent = customer.name.slice(0, 1).toLocaleUpperCase();
  setStatus(`Welcome back, ${customer.name}.`);
}

function getLoginDestination() {
  const requested = new URLSearchParams(location.search).get("next");
  return /^(dashboard|bookings|support|movies)\.html$|^booking\.html\?movie=[A-Za-z0-9_-]+$/.test(requested || "")
    ? `./${requested}`
    : "./dashboard.html";
}

function requireLogin() {
  location.replace(`./login.html?next=${encodeURIComponent(`${location.pathname.split("/").pop()}${location.search}`)}`);
}

async function loadCustomer() {
  if (!sessionStorage.getItem(customerTokenKey)) {
    requireLogin();
    return false;
  }
  try {
    const result = await apiRequest("/api/me");
    customer = result.user;
    updateCustomerProfile();
    await sendPresence();
    presenceTimer = window.setInterval(sendPresence, 20000);
    return true;
  } catch (error) {
    if (error.status === 401) {
      sessionStorage.removeItem(customerTokenKey);
      requireLogin();
      return false;
    }
    setStatus(error.message);
    showApiMessage(error.message, false);
    return false;
  }
}

async function sendPresence() {
  if (!customer) return;
  try {
    await apiRequest("/api/presence", { method: "POST", body: "{}" });
  } catch (error) {
    setStatus(error.message);
  }
}

function renderCustomerOrders(orders) {
  const count = document.querySelector("#my-order-count");
  const container = document.querySelector("#my-orders-list");
  if (!container) return;
  if (count) count.textContent = `${orders.length} ${orders.length === 1 ? "booking" : "bookings"}`;
  if (!orders.length) {
    container.innerHTML = '<p class="dashboard-empty">Your bookings will appear here.</p>';
    return;
  }
  container.innerHTML = orders.map((order) => `
    <article class="my-order-row">
      <div><strong>${escapeHtml(order.movieTitle)}</strong><span>${escapeHtml(order.quantity)} ${Number(order.quantity) === 1 ? "copy" : "copies"} · ${new Date(order.date).toLocaleDateString("en-US")}</span></div>
      <span class="status-pill">Received</span>
    </article>
  `).join("");
}

async function loadCustomerOrders() {
  try {
    const result = await apiRequest("/api/orders/mine");
    renderCustomerOrders(result.orders);
  } catch (error) {
    setStatus(error.message);
  }
}

function renderCustomerMessages(messages) {
  const container = document.querySelector("#customer-chat-messages");
  if (!container) return;
  const wasNearBottom = container.scrollHeight - container.scrollTop - container.clientHeight < 60;
  container.innerHTML = messages.map((message) => `
    <article class="chat-bubble ${escapeHtml(message.sender)}">
      <span>${message.sender === "customer" ? "You" : message.sender === "admin" ? "Admin" : "Support bot"}</span>
      <p>${escapeHtml(message.content)}</p>
      <time>${new Date(message.date).toLocaleTimeString("en-US", { hour: "2-digit", minute: "2-digit" })}</time>
    </article>
  `).join("") || '<p class="dashboard-empty">Our support team is ready to help.</p>';
  if (wasNearBottom || !container.scrollTop) container.scrollTop = container.scrollHeight;
}

async function loadMessages() {
  if (!customer) return;
  try {
    const result = await apiRequest("/api/chat/messages");
    renderCustomerMessages(result.messages);
  } catch (error) {
    setStatus(error.message);
  }
}

function renderBookingMovie() {
  const summary = document.querySelector("#booking-movie");
  const select = document.querySelector("#booking-movie-id");
  if (!summary || !select || !catalog.movies.length) return;
  const selectedId = new URLSearchParams(location.search).get("movie") || select.value;
  select.innerHTML = catalog.movies.map((movie) =>
    `<option value="${escapeHtml(movie.id)}"${movie.id === selectedId ? " selected" : ""}>${escapeHtml(movie.title)} (${escapeHtml(movie.year)})</option>`
  ).join("");
  const selectedMovie = catalog.movies.find((movie) => movie.id === select.value);
  summary.textContent = selectedMovie
    ? `${selectedMovie.contentType === "series" ? "Series" : "Movie"} · ${(selectedMovie.genres || [selectedMovie.genre]).join(", ")} · ${selectedMovie.year}${selectedMovie.contentType === "series" ? "" : ` · ${selectedMovie.duration} minutes`}`
    : "Choose a movie to continue.";
}

async function submitBooking(event) {
  event.preventDefault();
  const form = event.currentTarget;
  const submit = form.querySelector('[type="submit"]');
  const feedback = document.querySelector("#booking-feedback");
  submit.disabled = true;
  feedback.textContent = "";
  try {
    const values = new FormData(form);
    await apiRequest("/api/orders", {
      method: "POST",
      body: JSON.stringify({ movieId: values.get("movieId"), quantity: Number(values.get("quantity")) })
    });
    showToast("Booking submitted successfully.");
    location.assign("./bookings.html");
  } catch (error) {
    feedback.textContent = error.message;
  } finally {
    submit.disabled = false;
  }
}

async function handleLogin(event) {
  event.preventDefault();
  const form = event.currentTarget;
  const registering = document.querySelector('[data-auth-mode="register"]').classList.contains("active");
  const submit = form.querySelector('[type="submit"]');
  const feedback = document.querySelector("#auth-feedback");
  const values = Object.fromEntries(new FormData(form));
  submit.disabled = true;
  feedback.textContent = "";
  try {
    const result = await apiRequest(`/api/auth/${registering ? "register" : "login"}`, {
      method: "POST",
      body: JSON.stringify(registering
        ? values
        : { email: values.email, password: values.password })
    });
    sessionStorage.setItem(customerTokenKey, result.token);
    location.replace(getLoginDestination());
  } catch (error) {
    feedback.textContent = error.message;
  } finally {
    submit.disabled = false;
  }
}

async function signOut() {
  try {
    await apiRequest("/api/auth/logout", { method: "POST", body: "{}" });
  } catch (error) {
    console.error("Could not close the customer session cleanly.", error);
  } finally {
    sessionStorage.removeItem(customerTokenKey);
    window.clearInterval(presenceTimer);
    location.replace("./movies.html");
  }
}

function isYouTubeUrl(url) {
  return /youtube\.com\/watch\?v=|youtu\.be\/|youtube\.com\/embed\//.test(url);
}

function toYouTubeEmbed(url) {
  const match = url.match(/(?:watch\?v=|youtu\.be\/|embed\/)([a-zA-Z0-9_-]{11})/);
  if (!match) return url;
  // modestbranding=1 -> ficha logo ya YouTube kwenye control bar
  // rel=0 -> ona vidonge vya YouTube baada ya kuisha (hauondoe "More videos" kabisa kwenye standard embed)
  return `https://www.youtube.com/embed/${match[1]}?modestbranding=1&rel=0&showinfo=0`;
}

let currentTrailerMedia = null;

function openTrailer(movieId) {
  const movie = catalog.movies.find((item) => item.id === movieId);
  if (!movie?.trailerUrl) return;
  const dialog = document.querySelector("#trailer-dialog");
  const playerContainer = dialog.querySelector("#trailer-player");
  const feedback = dialog.querySelector("#trailer-error");
  feedback.textContent = "";
  playerContainer.innerHTML = "";
  currentTrailerMedia = null;
  dialog.querySelector("#trailer-title").textContent = movie.title;

  if (isYouTubeUrl(movie.trailerUrl)) {
    const embedUrl = toYouTubeEmbed(movie.trailerUrl) + (toYouTubeEmbed(movie.trailerUrl).includes("?") ? "&" : "?") + "autoplay=1&muted=1";
    const iframe = document.createElement("iframe");
    iframe.src = embedUrl;
    iframe.width = "100%";
    iframe.height = "100%";
    iframe.style.border = "none";
    iframe.allow = "accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture";
    iframe.allowFullscreen = true;
    iframe.loading = "lazy";
    iframe.setAttribute("playsinline", "");

    // Wrap iframe kwenye container ambayo huchoma YouTube branding nyingine (logo, more videos, links).
    const ytWrap = document.createElement("div");
    ytWrap.className = "yt-embed-wrap";
    ytWrap.style.position = "relative";
    ytWrap.style.overflow = "hidden";
    ytWrap.style.width = "100%";
    ytWrap.style.height = "100%";
    iframe.style.position = "absolute";
    iframe.style.top = "0";
    iframe.style.left = "0";
    iframe.style.width = "100%";
    iframe.style.height = "105%";
    iframe.style.transform = "scale(1.02)";
    iframe.style.transformOrigin = "top center";
    ytWrap.appendChild(iframe);
    playerContainer.appendChild(ytWrap);
    currentTrailerMedia = ytWrap;
  } else {
    const video = document.createElement("video");
    video.controls = true;
    video.playsInline = true;
    video.setAttribute("webkit-playsinline", "");
    video.preload = "none";
    video.style.width = "100%";
    video.style.height = "100%";
    video.src = mediaUrl(movie.trailerUrl);
    video.addEventListener("error", () => {
      feedback.textContent = "This trailer could not be played. Check that the video is available and uses a browser-supported format such as MP4 with H.264 video.";
    }, { once: true });
    playerContainer.appendChild(video);
    currentTrailerMedia = video;
    video.play().catch(() => {
      feedback.textContent = "The trailer is ready. Press Play to start it.";
    });
  }
  dialog.showModal();
}

function initializeMoviesPage() {
  loadMovies();
  window.setInterval(loadMovies, 15000);
  document.querySelector("#genre-filters").addEventListener("click", (event) => {
    const button = event.target.closest("[data-genre]");
    if (!button) return;
    catalog.activeGenre = button.dataset.genre;
    renderCatalog();
  });
  document.querySelector("#movie-search").addEventListener("input", renderCatalog);
  document.querySelector("#movie-sort").addEventListener("change", renderCatalog);
  document.querySelector("#clear-filters").addEventListener("click", () => {
    catalog.activeGenre = "All";
    document.querySelector("#movie-search").value = "";
    document.querySelector("#movie-sort").value = "popular";
    renderCatalog();
  });
  document.querySelector("#movie-grid").addEventListener("click", (event) => {
    const trailerButton = event.target.closest("[data-trailer-id]");
    if (trailerButton) openTrailer(trailerButton.dataset.trailerId);
  });
  const trailerDialog = document.querySelector("#trailer-dialog");
  if (trailerDialog) {
    trailerDialog.querySelector(".dialog-close").addEventListener("click", () => trailerDialog.close());
    trailerDialog.addEventListener("close", () => {
      const playerContainer = trailerDialog.querySelector("#trailer-player");
      // Dispose of any active video element fully so it cannot keep playing in background.
      if (currentTrailerMedia && currentTrailerMedia.tagName === "VIDEO") {
        const video = currentTrailerMedia;
        video.pause();
        video.removeAttribute("src");
        video.load();
        video.remove();
      }
      const iframe = playerContainer.querySelector("iframe");
      if (iframe) {
        iframe.src = "about:blank";
        iframe.remove();
      }
      playerContainer.innerHTML = "";
      currentTrailerMedia = null;
      trailerDialog.querySelector("#trailer-error").textContent = "";
    });
  }
}

function initializeLoginPage() {
  if (sessionStorage.getItem(customerTokenKey)) {
    location.replace(getLoginDestination());
    return;
  }
  document.querySelectorAll("[data-auth-mode]").forEach((button) => {
    button.addEventListener("click", () => setAuthMode(button.dataset.authMode || "register"));
  });
  document.querySelector("#customer-auth-form").addEventListener("submit", handleLogin);
}

async function initializeProtectedPage(page) {
  if (!await loadCustomer()) return;
  if (page === "dashboard" || page === "bookings") await loadCustomerOrders();
  if (page === "support") {
    await loadMessages();
    pageRefreshTimer = window.setInterval(loadMessages, 7000);
    document.querySelectorAll(".quick-questions button").forEach((button) => {
      button.addEventListener("click", () => {
        document.querySelector("#customer-chat-input").value = button.dataset.question;
        document.querySelector("#customer-chat-form").requestSubmit();
      });
    });
    document.querySelector("#customer-chat-form").addEventListener("submit", async (event) => {
      event.preventDefault();
      const form = event.currentTarget;
      const input = form.elements.content;
      const submit = form.querySelector('[type="submit"]');
      if (!input.value.trim()) return;
      submit.disabled = true;
      try {
        await apiRequest("/api/chat/messages", { method: "POST", body: JSON.stringify({ content: input.value.trim() }) });
        input.value = "";
        await loadMessages();
      } catch (error) {
        showToast(error.message);
      } finally {
        submit.disabled = false;
      }
    });
  }
}

document.addEventListener("DOMContentLoaded", () => {
  const page = document.body.dataset.page;
  document.querySelectorAll("#customer-logout").forEach((button) => button.addEventListener("click", signOut));
  if (page === "movies") initializeMoviesPage();
  if (page === "login") initializeLoginPage();
  if (page === "dashboard" || page === "bookings" || page === "support") initializeProtectedPage(page);
  if (page === "booking") {
    document.querySelector("#booking-form").addEventListener("submit", submitBooking);
    document.querySelector("#booking-movie-id").addEventListener("change", renderBookingMovie);
    loadMovies().then(() => initializeProtectedPage("booking"));
  }
});
