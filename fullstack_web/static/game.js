(() => {
  "use strict";

  const appRoot = document.getElementById("game-app");
  if (!appRoot) return;

  const token = document.querySelector('meta[name="csrf-token"]').content;
  const letters = "abcdefghijklmnopqrstuvwxyz".split("");
  const keyboard = document.getElementById("keyboard");
  const overlay = document.getElementById("result-modal");
  const message = document.getElementById("game-message");
  const resumeId = appRoot.dataset.resumeId || "";
  const isDailyMode = appRoot.dataset.daily === "1";
  let currentGame = null;
  let busy = false;
  let toastTimer = 0;

  const byId = (id) => document.getElementById(id);

  function showMessage(text, kind = "") {
    message.textContent = text;
    message.className = `game-message ${kind}`.trim();
  }

  function showToast(text) {
    const toast = byId("game-toast");
    if (!toast) return;
    toast.textContent = text;
    toast.classList.add("visible");
    window.clearTimeout(toastTimer);
    toastTimer = window.setTimeout(() => toast.classList.remove("visible"), 2600);
  }

  async function send(path, payload) {
    const response = await fetch(path, {
      method: payload === undefined ? "GET" : "POST",
      headers: {
        "Accept": "application/json",
        ...(payload === undefined ? {} : { "Content-Type": "application/json", "X-CSRF-Token": token })
      },
      ...(payload === undefined ? {} : { body: JSON.stringify(payload) })
    });
    const data = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(data.error || data.description || "The request could not be completed.");
    return data;
  }

  function render(game) {
    currentGame = game;
    byId("game-category").textContent = game.category;
    byId("game-difficulty").textContent = game.is_daily ? `${game.difficulty.toUpperCase()} · DAILY` : game.difficulty.toUpperCase();
    byId("miss-count").textContent = `${game.incorrect_guesses} / 6`;
    byId("game-status").textContent = game.status === "active" ? "In progress" : game.status === "won" ? "Word solved" : "Round over";
    byId("hint-copy").textContent = game.hints_left > 0 ? `Use hint (${game.hints_left})` : "No hints left";
    byId("hint-button").disabled = game.status !== "active" || game.hints_left < 1 || busy;

    const shown = game.masked_word.split(" ");
    const wordDisplay = byId("word-display");
    wordDisplay.textContent = "";
    shown.forEach((letter) => {
      const revealed = letter !== "_";
      const slot = document.createElement("span");
      slot.className = `letter-slot ${revealed ? "revealed" : ""}`;
      slot.setAttribute("aria-label", revealed ? letter : "hidden letter");
      slot.textContent = revealed ? letter : "";
      wordDisplay.appendChild(slot);
    });
    wordDisplay.setAttribute("aria-label", game.status === "active" ? "Hidden word" : `Word: ${shown.join("")}`);

    const incorrect = new Set(game.incorrect_letters);
    const guessed = new Set(game.guessed_letters);
    keyboard.querySelectorAll("button").forEach((button) => {
      const letter = button.dataset.letter;
      button.disabled = game.status !== "active" || guessed.has(letter) || busy;
      button.classList.toggle("correct", guessed.has(letter) && !incorrect.has(letter));
      button.classList.toggle("incorrect", incorrect.has(letter));
    });
    document.querySelectorAll(".person-part").forEach((part, index) => {
      part.classList.toggle("shown", index < game.incorrect_guesses);
    });

    if (game.status !== "active") showResult(game);
  }

  function showResult(game) {
    const won = game.status === "won";
    const word = game.masked_word.replaceAll(" ", "");
    byId("result-icon").textContent = won ? "✓" : "×";
    byId("result-icon").classList.toggle("loss", !won);
    byId("result-title").textContent = won ? (game.is_daily ? "Daily conquered" : "Word conquered") : "Game over";
    byId("result-copy").textContent = won
      ? `You found ${word.toUpperCase()} with ${game.incorrect_guesses} incorrect ${game.incorrect_guesses === 1 ? "guess" : "guesses"}.`
      : `The word was ${word.toUpperCase()}. Your next round is waiting.`;
    const pointsEl = byId("result-points");
    pointsEl.textContent = `${game.score.toLocaleString()} `;
    const label = document.createElement("small");
    label.textContent = "POINTS EARNED";
    pointsEl.appendChild(label);
    overlay.classList.add("open");
    overlay.setAttribute("aria-hidden", "false");
    const playAgain = byId("play-again");
    if (playAgain) playAgain.focus();
  }

  async function startGame() {
    if (busy) return;
    busy = true;
    keyboard.querySelectorAll("button").forEach((button) => { button.disabled = true; });
    byId("hint-button").disabled = true;
    byId("game-status").textContent = "Starting";
    try {
      const endpoint = isDailyMode ? "/api/daily/start" : "/api/games";
      const payload = isDailyMode ? {} : {
        difficulty: byId("difficulty").value,
        category: byId("category").value
      };
      const { game } = await send(endpoint, payload);
      render(game);
      if (game.status === "active") {
        showMessage(isDailyMode ? "Today's Daily Challenge is live. (+50 bonus on win!)" : "Choose a letter to begin.");
      }
    } catch (error) {
      byId("game-status").textContent = "Unavailable";
      showMessage(error.message, "error");
      showToast(error.message);
    } finally {
      busy = false;
      if (currentGame?.status === "active") render(currentGame);
    }
  }

  async function initGame() {
    if (isDailyMode) {
      await startGame();
      return;
    }
    busy = true;
    let resumed = false;
    byId("game-status").textContent = "Loading";
    try {
      if (resumeId) {
        const { game } = await send(`/api/games/${resumeId}`);
        if (game && game.status === "active") {
          resumed = true;
          render(game);
          showMessage("Resumed your active round. Make your next move.", "success");
          return;
        }
      } else {
        const { game } = await send("/api/games/active");
        if (game && game.status === "active") {
          resumed = true;
          render(game);
          showMessage("Continuing your active round. Click 'New round' to start fresh.", "success");
          return;
        }
      }
    } catch (_error) {
      // Fall through to starting a new round cleanly
    } finally {
      busy = false;
      if (resumed && currentGame?.status === "active") render(currentGame);
    }
    await startGame();
  }

  async function submitGuess(letter) {
    if (!currentGame || currentGame.status !== "active" || busy) return;
    busy = true;
    render({ ...currentGame });
    try {
      const { game, correct } = await send(`/api/games/${currentGame.id}/guess`, { letter });
      render(game);
      if (game.status === "active") {
        showMessage(correct ? "Good call. Keep it going." : "Not quite. Choose another letter.", correct ? "success" : "");
      }
    } catch (error) {
      showMessage(error.message, "error");
      showToast(error.message);
    } finally {
      busy = false;
      if (currentGame?.status === "active") render(currentGame);
    }
  }

  async function requestHint() {
    if (!currentGame || currentGame.status !== "active" || busy) return;
    busy = true;
    render({ ...currentGame });
    try {
      const { game, revealed } = await send(`/api/games/${currentGame.id}/hint`, {});
      render(game);
      if (game.status === "active") {
        showMessage(`Hint: ${game.hint} Letter revealed: ${revealed.toUpperCase()}.`, "success");
      }
    } catch (error) {
      showMessage(error.message, "error");
      showToast(error.message);
    } finally {
      busy = false;
      if (currentGame?.status === "active") render(currentGame);
    }
  }

  keyboard.textContent = "";
  letters.forEach((letter) => {
    const btn = document.createElement("button");
    btn.className = "key-button";
    btn.type = "button";
    btn.dataset.letter = letter;
    btn.setAttribute("aria-label", `Guess ${letter.toUpperCase()}`);
    btn.textContent = letter.toUpperCase();
    btn.addEventListener("click", () => submitGuess(letter));
    keyboard.appendChild(btn);
  });

  const newGameBtn = byId("new-game");
  if (newGameBtn) newGameBtn.addEventListener("click", startGame);
  byId("hint-button").addEventListener("click", requestHint);

  const reloadFresh = () => {
    if (isDailyMode) {
      window.location.href = "/daily";
    } else {
      window.location.href = "/dashboard";
    }
  };
  const playAgainBtn = byId("play-again");
  if (playAgainBtn) playAgainBtn.addEventListener("click", reloadFresh);
  const closeResultBtn = byId("close-result");
  if (closeResultBtn) closeResultBtn.addEventListener("click", reloadFresh);
  overlay.addEventListener("click", (event) => {
    if (event.target === overlay) reloadFresh();
  });
  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && overlay.classList.contains("open")) reloadFresh();
    if (/^[a-z]$/i.test(event.key) && !event.ctrlKey && !event.metaKey && !["INPUT", "TEXTAREA", "SELECT"].includes(document.activeElement.tagName)) {
      submitGuess(event.key.toLowerCase());
    }
  });

  initGame();
})();
