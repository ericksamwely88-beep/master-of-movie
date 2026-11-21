const { escapeHtml, posterFor, mediaUrl, apiBase, showToast } = window.MovieUI;
const tokenKey = "masterOfMovie.adminToken";
const standardGenres = [
  "Action", "Adventure", "Animation", "Comedy", "Documentary",
  "Drama", "Horror", "Romance", "Sci-Fi", "Thriller"
];
let customGenres = [];
const state = {
  movies: [],
  orders: [],
  messages: [],
  customers: [],
  selectedCustomerId: "",
  loading: false
};

const customerUrl = document.querySelector('meta[name="movie-customer-url"]').content.trim()
  || new URL("/frontend/", location.origin).href;
document.querySelectorAll("[data-customer-link]").forEach((link) => {
  link.href = customerUrl;
});

function setText(id, value) {
  const element = document.getElementById(id);
  if (element) element.textContent = value;
}

function setHtml(id, value) {
  const element = document.getElementById(id);
  if (element) element.innerHTML = value;
}

function toggleHidden(id, hidden) {
  document.getElementById(id)?.classList.toggle("hidden", hidden);
}

function renderGenreChoices() {
  const container = document.querySelector("#genre-checkboxes");
  if (!container) return;
  const selected = new Set(
    [...container.querySelectorAll('input[name="genres"]:checked')].map((input) => input.value)
  );
  container.innerHTML = [...standardGenres, ...customGenres].map((genre) => `
    <label class="genre-choice"><input type="checkbox" name="genres" value="${escapeHtml(genre)}"${selected.has(genre) ? " checked" : ""}><span>${escapeHtml(genre)}</span></label>
  `).join("");
}

function setMovieContentType(contentType) {
  const duration = document.querySelector("#duration-field input");
  const isMovie = contentType === "movie";
  toggleHidden("duration-field", !isMovie);
  duration.required = isMovie;
  duration.disabled = !isMovie;
}

async function apiRequest(path, options = {}) {
  const headers = { ...options.headers };
  if (options.body && !(options.body instanceof Blob)) headers["Content-Type"] = "application/json";
  const token = sessionStorage.getItem(tokenKey);
  if (token) headers.Authorization = `Bearer ${token}`;
  let response;
  try {
    response = await fetch(`${apiBase}${path}`, { ...options, headers });
  } catch {
    throw new Error(`The API server is unavailable (${apiBase}). Start server/app.py and check the movie-api-url setting.`);
  }
  const result = await response.json().catch(() => ({}));
  if (response.status === 401 && path !== "/api/admin/login") {
    sessionStorage.removeItem(tokenKey);
    location.replace("./login.html");
  }
  if (!response.ok) {
    if (response.status === 404) {
      throw new Error(`The API endpoint was not found at ${apiBase}. Start server/app.py and check the movie-api-url setting.`);
    }
    throw new Error(result.error || `The request failed (${response.status}).`);
  }
  return result;
}

function setApiMessage(message) {
  const element = document.querySelector("#admin-api-message");
  if (element) {
    element.textContent = message;
    element.classList.toggle("hidden", !message);
  }
  setText("admin-connection-status", message ? "Connection lost" : "Connected");
}

function renderMovies() {
  const { movies } = state;
  setText("admin-movie-total", movies.length);
  setText("library-count", `${movies.length} ${movies.length === 1 ? "movie" : "movies"}`);
  toggleHidden("admin-empty", movies.length > 0);
  setHtml("admin-movie-list", movies.map((movie) => `
    <article class="admin-movie-row">
      <img class="admin-thumb" src="${escapeHtml(mediaUrl(movie.image) || posterFor(movie))}" alt="">
      <div class="admin-movie-details">
        <strong>${escapeHtml(movie.title)}</strong>
        <span>${escapeHtml((movie.genres || [movie.genre]).join(", "))} · ${movie.contentType === "series" ? "Series" : "Movie"} · ${escapeHtml(movie.year)} · ★ ${escapeHtml(movie.rating)}${movie.trailer ? " · Trailer available" : ""}</span>
      </div>
      <button class="delete-movie" type="button" data-delete-id="${escapeHtml(movie.id)}" aria-label="Delete ${escapeHtml(movie.title)}">×</button>
    </article>
  `).join(""));
}

function renderOrders() {
  const { orders } = state;
  setText("admin-order-total", orders.length);
  setText("booking-badge", orders.length);
  setText("orders-count", `${orders.length} ${orders.length === 1 ? "booking" : "bookings"}`);
  const rows = orders.map((order) => `
    <tr>
      <td>${escapeHtml(order.movieTitle)}</td><td>${escapeHtml(order.customer)}</td><td>${escapeHtml(order.phone)}</td>
      <td>${escapeHtml(order.quantity)}</td><td>${new Date(order.date).toLocaleDateString("en-US")}</td>
      <td><span class="status-pill">Received</span></td>
    </tr>
  `).join("");
  setHtml("orders-body", rows);
  setHtml("overview-orders-body", orders.slice(0, 7).map((order) => `
    <tr><td>${escapeHtml(order.movieTitle)}</td><td>${escapeHtml(order.customer)}</td><td>${escapeHtml(order.phone)}</td>
    <td>${escapeHtml(order.quantity)}</td><td>${new Date(order.date).toLocaleDateString("en-US")}</td></tr>
  `).join(""));
  toggleHidden("orders-empty", orders.length > 0);
  toggleHidden("overview-orders-empty", orders.length > 0);
}

function renderOnline() {
  const customers = state.customers;
  setText("admin-online-total", customers.length);
  setText("online-count", `${customers.length} ${customers.length === 1 ? "customer" : "customers"} online`);
  toggleHidden("online-empty", customers.length > 0);
  setHtml("online-body", customers.map((user) => `
    <tr><td>${escapeHtml(user.name)}</td><td>${escapeHtml(user.email)}</td><td>${escapeHtml(user.phone)}</td>
    <td>${new Date(user.lastSeen).toLocaleTimeString("en-US", { hour: "2-digit", minute: "2-digit", second: "2-digit" })}</td>
    <td><span class="status-pill">Online</span></td></tr>
  `).join(""));
}

function getConversations() {
  const conversations = new Map();
  for (const message of state.messages) {
    let conversation = conversations.get(message.customerId);
    if (!conversation) {
      conversation = { customerId: message.customerId, customerName: message.customerName, latest: message, unread: 0 };
      conversations.set(message.customerId, conversation);
    }
    if (message.id > conversation.latest.id) conversation.latest = message;
    if (message.sender === "customer" && !message.seen) conversation.unread += 1;
  }
  return [...conversations.values()].sort((a, b) => b.latest.id - a.latest.id);
}

function renderMessages() {
  const conversations = getConversations();
  const unread = state.messages.filter((message) => message.sender === "customer" && !message.seen).length;
  setText("admin-message-total", conversations.length);
  setText("message-badge", unread);
  setText("conversations-count", `${conversations.length} ${conversations.length === 1 ? "conversation" : "conversations"}`);
  const list = document.querySelector("#conversation-list");
  if (list) {
    list.innerHTML = conversations.map((conversation) => `
      <button class="conversation-item${conversation.customerId === state.selectedCustomerId ? " active" : ""}" type="button" data-customer-id="${escapeHtml(conversation.customerId)}">
        <span class="customer-avatar">${escapeHtml(conversation.customerName.slice(0, 1).toLocaleUpperCase())}</span>
        <span class="conversation-copy"><strong>${escapeHtml(conversation.customerName)}</strong><span>${escapeHtml(conversation.latest.content)}</span></span>
        ${conversation.unread ? `<b class="unread-badge">${conversation.unread}</b>` : ""}
      </button>
    `).join("") || '<div class="admin-empty">No messages yet.</div>';
  }

  if (!state.selectedCustomerId || !conversations.some((item) => item.customerId === state.selectedCustomerId)) {
    if (conversations.length) state.selectedCustomerId = conversations[0].customerId;
  }
  renderSelectedConversation();
}

function renderSelectedConversation() {
  const selected = state.selectedCustomerId;
  const conversation = getConversations().find((item) => item.customerId === selected);
  const heading = document.querySelector("#admin-chat-heading");
  const input = document.querySelector("#admin-reply-input");
  const submit = document.querySelector("#admin-reply-form [type='submit']");
  const container = document.querySelector("#admin-chat-messages");
  if (!heading || !input || !submit || !container) return;
  if (!conversation) {
    heading.textContent = "Select a customer";
    container.innerHTML = '<div class="admin-empty">Conversations will appear here.</div>';
    input.disabled = true;
    submit.disabled = true;
    return;
  }
  heading.textContent = `Conversation with ${conversation.customerName}`;
  input.disabled = false;
  submit.disabled = false;
  const messages = state.messages.filter((message) => message.customerId === selected).sort((a, b) => a.id - b.id);
  container.innerHTML = messages.map((message) => `
    <article class="chat-bubble ${escapeHtml(message.sender)}">
      <span>${message.sender === "customer" ? "Customer" : message.sender === "admin" ? "Admin" : "Bot"}</span>
      <p>${escapeHtml(message.content)}</p>
      <time>${new Date(message.date).toLocaleString("en-US", { dateStyle: "short", timeStyle: "short" })}</time>
    </article>
  `).join("");
  container.scrollTop = container.scrollHeight;
}

async function refreshDashboard() {
  if (state.loading || !sessionStorage.getItem(tokenKey)) return;
  state.loading = true;
  try {
    const [movieResult, orderResult, onlineResult, messageResult] = await Promise.all([
      apiRequest("/api/movies"),
      apiRequest("/api/admin/orders"),
      apiRequest("/api/admin/online"),
      apiRequest("/api/admin/messages")
    ]);
    state.movies = movieResult.movies;
    state.orders = orderResult.orders;
    state.customers = onlineResult.customers;
    state.messages = messageResult.messages;
    renderMovies();
    renderOrders();
    renderOnline();
    renderMessages();
    setApiMessage("");
  } catch (error) {
    setApiMessage(error.message);
  } finally {
    state.loading = false;
  }
}

async function uploadMedia(file) {
  if (!file) return "";
  if (file.size > 50 * 1024 * 1024) throw new Error(`${file.name}: file size exceeds 50 MB.`);
  const result = await apiRequest("/api/admin/uploads", {
    method: "POST",
    headers: {
      "Content-Type": file.type,
      "X-Upload-Name": encodeURIComponent(file.name)
    },
    body: file
  });
  return result.url;
}

document.addEventListener("DOMContentLoaded", () => {
  const page = document.body.dataset.adminPage;
  const loginForm = document.querySelector("#admin-login-form");
  if (!page) {
    location.replace(sessionStorage.getItem(tokenKey) ? "./dashboard.html" : "./login.html");
    return;
  }
  if (page === "login") {
    if (sessionStorage.getItem(tokenKey)) {
      location.replace("./dashboard.html");
      return;
    }
    loginForm.addEventListener("submit", async (event) => {
      event.preventDefault();
      const form = event.currentTarget;
      const button = form.querySelector('[type="submit"]');
      const feedback = document.querySelector("#login-feedback");
      button.disabled = true;
      feedback.textContent = "";
      try {
        const result = await apiRequest("/api/admin/login", {
          method: "POST",
          body: JSON.stringify({ password: new FormData(form).get("password") })
        });
        sessionStorage.setItem(tokenKey, result.token);
        form.reset();
        location.replace("./dashboard.html");
      } catch (error) {
        feedback.textContent = error.message;
      } finally {
        button.disabled = false;
      }
    });
    return;
  }

  if (!sessionStorage.getItem(tokenKey)) {
    location.replace("./login.html");
    return;
  }

  document.querySelector("#admin-logout")?.addEventListener("click", async () => {
    try {
      await apiRequest("/api/admin/logout", { method: "POST", body: "{}" });
    } catch (error) {
      console.error("Could not close the admin session cleanly.", error);
    } finally {
      sessionStorage.removeItem(tokenKey);
      location.replace("./login.html");
    }
  });

  if (page === "movies") {
    renderGenreChoices();
    document.querySelector("#movie-content-type").addEventListener("change", (event) => {
      setMovieContentType(event.currentTarget.value);
    });
    document.querySelector("#add-custom-genre").addEventListener("click", () => {
      const input = document.querySelector("#custom-genre");
      const genre = input.value.trim().replace(/\s+/g, " ");
      const knownGenres = [...standardGenres, ...customGenres];
      if (!genre || knownGenres.some((known) => known.toLocaleLowerCase() === genre.toLocaleLowerCase())) {
        input.focus();
        return;
      }
      customGenres.push(genre);
      renderGenreChoices();
      const checkbox = [...document.querySelectorAll('#genre-checkboxes input[name="genres"]')]
        .find((item) => item.value === genre);
      if (checkbox) checkbox.checked = true;
      input.value = "";
      input.focus();
    });
    document.querySelector("#custom-genre").addEventListener("keydown", (event) => {
      if (event.key === "Enter") {
        event.preventDefault();
        document.querySelector("#add-custom-genre").click();
      }
    });
    document.querySelector("#movie-content-type").dispatchEvent(new Event("change"));
  }

  document.querySelector("#admin-movie-list")?.addEventListener("click", async (event) => {
    const button = event.target.closest("[data-delete-id]");
    if (!button || !window.confirm("Delete this movie and its trailer?")) return;
    button.disabled = true;
    try {
      await apiRequest(`/api/admin/movies/${encodeURIComponent(button.dataset.deleteId)}`, { method: "DELETE" });
      await refreshDashboard();
      showToast("Movie deleted.");
    } catch (error) {
      setApiMessage(error.message);
      button.disabled = false;
    }
  });

  document.querySelector("#add-movie-form")?.addEventListener("submit", async (event) => {
    event.preventDefault();
    const form = event.currentTarget;
    const values = Object.fromEntries(new FormData(form));
    const feedback = document.querySelector("#admin-feedback");
    const button = form.querySelector('[type="submit"]');
    feedback.textContent = "";
    button.disabled = true;
    const uploaded = [];
    try {
      let image = values.image.trim();
      let trailer = values.trailer.trim();
      const trailerUrl = values.trailer.trim();
      if (form.elements.posterFile.files[0]) {
        image = await uploadMedia(form.elements.posterFile.files[0]);
        uploaded.push(image);
      }
      if (form.elements.trailerFile.files[0]) {
        trailer = await uploadMedia(form.elements.trailerFile.files[0]);
        uploaded.push(trailer);
      }
      await apiRequest("/api/admin/movies", {
        method: "POST",
        body: JSON.stringify({
          title: values.title.trim(),
          genre: [...form.querySelectorAll('input[name="genres"]:checked')].map((input) => input.value).join(", "),
          genres: [...form.querySelectorAll('input[name="genres"]:checked')].map((input) => input.value),
          contentType: values.contentType,
          year: Number(values.year),
          duration: values.contentType === "movie" ? Number(values.duration) : null,
          rating: Number(values.rating),
          description: values.description.trim(),
          image,
          trailer,
          trailerUrl
        })
      });
      form.reset();
      form.elements.year.value = new Date().getFullYear();
      form.elements.rating.value = "8.0";
      customGenres = [];
      renderGenreChoices();
      setMovieContentType("movie");
      await refreshDashboard();
      showToast("Movie published.");
    } catch (error) {
      for (const url of uploaded) {
        try {
          await apiRequest(`/api/admin/uploads/${encodeURIComponent(url.split("/").pop())}`, { method: "DELETE" });
        } catch (cleanupError) {
          console.error("Could not remove an unused upload.", cleanupError);
        }
      }
      feedback.textContent = error.message;
    } finally {
      button.disabled = false;
    }
  });

  document.querySelector("#conversation-list")?.addEventListener("click", async (event) => {
    const button = event.target.closest("[data-customer-id]");
    if (!button) return;
    state.selectedCustomerId = button.dataset.customerId;
    renderMessages();
    try {
      await apiRequest("/api/admin/messages/read", {
        method: "POST",
        body: JSON.stringify({ customerId: state.selectedCustomerId })
      });
      await refreshDashboard();
    } catch (error) {
      setApiMessage(error.message);
    }
  });

  document.querySelector("#admin-reply-form")?.addEventListener("submit", async (event) => {
    event.preventDefault();
    const form = event.currentTarget;
    const input = form.elements.content;
    const submit = form.querySelector('[type="submit"]');
    if (!state.selectedCustomerId || !input.value.trim()) return;
    submit.disabled = true;
    try {
      await apiRequest("/api/admin/messages/reply", {
        method: "POST",
        body: JSON.stringify({ customerId: state.selectedCustomerId, content: input.value.trim() })
      });
      input.value = "";
      await refreshDashboard();
    } catch (error) {
      setApiMessage(error.message);
    } finally {
      submit.disabled = false;
    }
  });

  refreshDashboard();
  window.setInterval(refreshDashboard, 10000);
});
