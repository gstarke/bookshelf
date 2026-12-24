const STATUSES = [
  { id: "reading", label: "Reading" },
  { id: "want", label: "Want to read" },
  { id: "finished", label: "Finished" },
];

const statusLabel = Object.fromEntries(STATUSES.map((status) => [status.id, status.label]));

const state = {
  books: [],
  filter: "all",
  query: "",
};

const listEl = document.querySelector("#list");
const summaryEl = document.querySelector("#summary");
const bannerEl = document.querySelector("#banner");

const searchEl = document.querySelector("#search");

const googleSearchInput = document.querySelector("#google-search-input");
const googleSearchButton = document.querySelector("#google-search-button");
const googleResultsEl = document.querySelector("#google-results");

function showBanner(message) {
  bannerEl.hidden = !message;
  bannerEl.textContent = message || "";
}

async function request(url, options) {
  const response = await fetch(url, {
    headers: { "Content-Type": "application/json" },
    ...options,
  });
  const data = await response.json().catch(() => ({}));
  if (response.status === 401) {
    window.location.href = "/login";
    throw new Error("Authentication required");
  }
  if (!response.ok) {
    throw new Error(data.error || "Request failed");
  }
  return data;
}

async function loadBooks() {
  state.books = await request("/api/books");
  render();
}

function counts() {
  const tally = { all: state.books.length, want: 0, reading: 0, finished: 0 };
  for (const book of state.books) tally[book.status] += 1;
  return tally;
}

function visibleBooks() {
  const query = state.query.trim().toLowerCase();
  return state.books.filter((book) => {
    const matchesShelf = state.filter === "all" || book.status === state.filter;
    const haystack = `${book.title} ${book.author} ${book.published_date || ""} ${book.format || ""}`.toLowerCase();
    return matchesShelf && (!query || haystack.includes(query));
  });
}

function optionList(selected) {
  return STATUSES.map(
    (status) =>
      `<option value="${status.id}"${status.id === selected ? " selected" : ""}>${status.label}</option>`
  ).join("");
}

function bookCard(book) {
  const article = document.createElement("article");
  article.className = "book";
  article.dataset.status = book.status;
  article.dataset.id = String(book.id);
  article.innerHTML = `
    <div class="spine" aria-hidden="true"></div>
    <div class="book-body">
      <div>
        <h3></h3>
        <p class="author"></p>
      </div>
      <div class="book-actions">
        <label>
          <span class="visually-hidden">Shelf for this book</span>
          <select class="status">${optionList(book.status)}</select>
        </label>
        <div class="row-buttons">
          <button type="button" class="text-button edit">Edit</button>
          <button type="button" class="text-button finished">Finished</button>
          <button type="button" class="text-button danger delete">Remove</button>
        </div>
      </div>
      <p class="saved" hidden></p>
    </div>
  `;
  article.querySelector("h3").textContent = book.title;
  const bylineParts = [book.author || "Author unknown", book.published_date, book.format];
  if (book.status === "reading" && (book.progress_value !== undefined && book.progress_value !== null)) {
    const progressText = book.progress_type === "percent" 
      ? `${book.progress_value}%` 
      : `Page ${book.progress_value}`;
    bylineParts.push(progressText);
  }
  const byline = bylineParts.filter(Boolean).join(" · ");
  article.querySelector(".author").textContent = byline;
  return article;
}

function render() {
  const tally = counts();
  const reading = tally.reading === 1 ? "1 book open" : `${tally.reading} books open`;
  const waiting = tally.want === 1 ? "1 waiting" : `${tally.want} waiting`;
  summaryEl.textContent = state.books.length
    ? `${reading} · ${waiting}`
    : "Your shelves are empty";

  for (const button of document.querySelectorAll(".filter")) {
    const status = button.dataset.status;
    const count = tally[status];
    const name = status === "all" ? "All" : statusLabel[status];
    button.textContent = `${name} ${count}`;
    const active = status === state.filter;
    button.classList.toggle("is-active", active);
    button.setAttribute("aria-selected", active ? "true" : "false");
  }

  const books = visibleBooks();
  listEl.replaceChildren();
  if (!books.length) {
    const empty = document.createElement("p");
    empty.className = "empty";
    empty.textContent = state.books.length
      ? "Nothing matches this shelf."
      : "Add the first book you want to read.";
    listEl.append(empty);
    return;
  }

  const groups = state.filter === "all"
    ? STATUSES.map((status) => ({
        label: status.label,
        books: books.filter((book) => book.status === status.id),
      })).filter((group) => group.books.length)
    : [{ label: statusLabel[state.filter], books }];

  for (const group of groups) {
    const section = document.createElement("section");
    section.className = "shelf";
    const heading = document.createElement("h2");
    heading.textContent = group.label;
    const stack = document.createElement("div");
    stack.className = "shelf-books";
    stack.append(...group.books.map(bookCard));
    section.append(heading, stack);
    listEl.append(section);
  }
}

function replaceBook(book) {
  state.books = state.books.map((item) => (item.id === book.id ? book : item));
  render();
}

function flash(article, message) {
  const note = article.querySelector(".saved");
  if (!note) return;
  note.hidden = false;
  note.textContent = message;
}

listEl.addEventListener("change", async (event) => {
  const select = event.target.closest(".status");
  if (!select) return;
  const article = select.closest(".book");
  const id = Number(article.dataset.id);
  const previous = state.books.find((book) => book.id === id);
  try {
    const book = await request(`/api/books/${id}`, {
      method: "PATCH",
      body: JSON.stringify({ status: select.value }),
    });
    replaceBook(book);
  } catch (error) {
    select.value = previous?.status || "want";
    showBanner(error.message);
  }
});

listEl.addEventListener("click", async (event) => {
  const article = event.target.closest(".book");
  if (!article) return;
  const id = Number(article.dataset.id);
  const book = state.books.find((item) => item.id === id);
  if (!book) return;

  if (event.target.closest(".delete")) {
    if (!window.confirm(`Remove “${book.title}” from your bookshelf?`)) return;
    try {
      await request(`/api/books/${id}`, { method: "DELETE" });
      state.books = state.books.filter((item) => item.id !== id);
      showBanner("");
      render();
    } catch (error) {
      showBanner(error.message);
    }
    return;
  }

  if (event.target.closest(".finished")) {
    try {
      const updated = await request(`/api/books/${id}`, {
        method: "PATCH",
        body: JSON.stringify({ status: "finished" }),
      });
      replaceBook(updated);
      showBanner(`Marked “${updated.title}” as finished!`);
    } catch (error) {
      showBanner(error.message);
    }
    return;
  }

  if (event.target.closest(".edit")) {
    openEditor(article, book);
  }
});

function openEditor(article, book) {
  if (article.querySelector(".editor")) return;
  const body = article.querySelector(".book-body");
  const editor = document.createElement("form");
  editor.className = "editor";
  editor.innerHTML = `
    <div class="edit-grid">
      <label>Title <input name="title" required maxlength="300"></label>
      <label>Author <input name="author" required maxlength="200"></label>
      <label>Published <input type="date" name="published_date" required></label>
      <div class="progress-inputs">
        <label>Progress</label>
        <input name="progress_value" type="number" min="0">
        <select name="progress_type">
          <option value="percent">%</option>
          <option value="page">Page</option>
        </select>
      </div>
    </div>
    <label>Notes <textarea class="notes" name="notes" maxlength="5000"></textarea></label>
    <div class="row-buttons">
      <button type="submit" class="text-button">Save</button>
      <button type="button" class="text-button cancel">Cancel</button>
    </div>
  `;
  editor.elements.title.value = book.title;
  editor.elements.author.value = book.author;
  editor.elements.published_date.value = book.published_date;
  editor.elements.progress_value.value = book.progress_value;
  editor.elements.progress_type.value = book.progress_type;
  editor.elements.notes.value = book.notes;
  editor.querySelector(".cancel").addEventListener("click", () => editor.remove());
  editor.addEventListener("submit", async (event) => {
    event.preventDefault();
    try {
      const updated = await request(`/api/books/${book.id}`, {
        method: "PATCH",
        body: JSON.stringify({
          title: editor.elements.title.value,
          author: editor.elements.author.value,
          published_date: editor.elements.published_date.value,
          progress_value: editor.elements.progress_value.value,
          progress_type: editor.elements.progress_type.value,
          notes: editor.elements.notes.value,
        }),
      });
      showBanner("");
      replaceBook(updated);
    } catch (error) {
      showBanner(error.message);
    }
  });
  body.append(editor);
  editor.elements.title.focus();
}



document.querySelector(".filters").addEventListener("click", (event) => {
  const button = event.target.closest(".filter");
  if (!button) return;
  state.filter = button.dataset.status;
  render();
});

searchEl.addEventListener("input", () => {
  state.query = searchEl.value;
  render();
});

async function searchGoogleBooks() {
  const query = googleSearchInput.value.trim();
  if (!query) return;

  googleResultsEl.hidden = false;
  googleResultsEl.innerHTML = "<p>Searching Google Books...</p>";

  try {
    const results = await request(`/api/books/search?q=${encodeURIComponent(query)}`);
    renderGoogleResults(results);
  } catch (error) {
    googleResultsEl.innerHTML = `<p class="form-error">${error.message}</p>`;
  }
}

function renderGoogleResults(results) {
  if (!results.length) {
    googleResultsEl.innerHTML = "<p>No books found. Try a different search.</p>";
    return;
  }

  googleResultsEl.innerHTML = "";
  for (const book of results) {
    const card = document.createElement("div");
    card.className = "google-result-card";
    card.innerHTML = `
      <div class="google-result-info">
        <h4>${book.title}</h4>
        <p>${book.author} · ${book.published_date}</p>
        ${book.description ? `<p class="google-result-description">${book.description}</p>` : ""}
      </div>
      <button type="button" class="add-google-book">Add to bookshelf</button>
    `;
    card.querySelector(".add-google-book").addEventListener("click", async () => {
      try {
        const newBook = await request("/api/books", {
          method: "POST",
          body: JSON.stringify({
            title: book.title,
            author: book.author,
            published_date: book.published_date === "Unknown" ? "2000-01-01" : book.published_date.substring(0, 10),
            status: "want",
          }),
        });
        state.books = [newBook, ...state.books];
        showBanner(`Added “${book.title}” to your bookshelf.`);
        render();
        googleResultsEl.hidden = true;
        googleSearchInput.value = "";
      } catch (error) {
        showBanner(error.message);
      }
    });
    googleResultsEl.append(card);
  }
}

googleSearchButton.addEventListener("click", searchGoogleBooks);
googleSearchInput.addEventListener("keydown", (event) => {
  if (event.key === "Enter") searchGoogleBooks();
});

const settingsModal = document.querySelector("#settings-modal");
const settingsButton = document.querySelector("#settings-button");
const closeSettings = document.querySelector("#close-settings");
const fbStatusEl = document.querySelector("#facebook-connection-status");

async function updateFacebookStatus() {
  try {
    const status = await request("/api/user/facebook-status");
    if (status.connected) {
      fbStatusEl.innerHTML = `<p>✅ Connected to Facebook!</p>`;
    } else {
      fbStatusEl.innerHTML = `<a href="/login/facebook" class="connect-button">Connect to Facebook</a>`;
    }
  } catch (error) {
    fbStatusEl.innerHTML = `<p class="form-error">Error checking Facebook status: ${error.message}</p>`;
  }
}

settingsButton.addEventListener("click", () => {
  settingsModal.hidden = false;
  updateFacebookStatus();
});

closeSettings.addEventListener("click", () => {
  settingsModal.hidden = true;
});

window.addEventListener("click", (event) => {
  if (event.target === settingsModal) {
    settingsModal.hidden = true;
  }
});

loadBooks().catch((error) => {
  summaryEl.textContent = "Could not load your books";
  showBanner(error.message);
});
