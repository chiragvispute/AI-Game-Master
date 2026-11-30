(() => {
  const storyLog = document.querySelector("#story-log");
  const form = document.querySelector("#command-form");
  const input = document.querySelector("#command-input");
  const sendButton = document.querySelector("#send-command");
  const newButton = document.querySelector("#new-game");
  const saveButton = document.querySelector("#save-game");
  const loadButton = document.querySelector("#load-game");
  const debugToggle = document.querySelector("#debug-toggle");
  const debugPanel = document.querySelector("#debug-panel");
  const thinking = document.querySelector("#thinking");
  const thinkingLabel = document.querySelector("#thinking-label");
  const errorPanel = document.querySelector("#error-panel");
  const retryButton = document.querySelector("#retry");
  const connectionStatus = document.querySelector("#connection-status");
  const ending = document.querySelector("#ending");
  const roomItems = document.querySelector("#room-items");
  const roomExits = document.querySelector("#room-exits");
  const shopGuide = document.querySelector("#shop-guide");
  const shopTitle = document.querySelector("#shop-title");
  const shopStock = document.querySelector("#shop-stock");

  let world = null;
  let state = null;
  let sessionId = null;
  let lastInput = "";
  let busy = false;

  async function request(path, options = {}) {
    const response = await fetch(path, {
      headers: { "Content-Type": "application/json" },
      ...options,
    });
    const body = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(body.error || "Request failed");
    return body;
  }

  function setConnection(text, isError = false) {
    connectionStatus.textContent = text;
    connectionStatus.classList.toggle("is-error", isError);
  }

  function appendEntry(className, text) {
    const entry = document.createElement("article");
    entry.className = `story-entry ${className}`;
    const paragraph = document.createElement("p");
    paragraph.textContent = text;
    entry.append(paragraph);
    storyLog.append(entry);
    storyLog.scrollTop = storyLog.scrollHeight;
  }

  function appendIntro() {
    storyLog.replaceChildren();
    const entry = document.createElement("article");
    entry.className = "story-entry story-intro";
    const first = document.createElement("p");
    first.textContent = "Welcome to Hearthlight, a quiet old house with a little mystery to solve.";
    const second = document.createElement("p");
    second.className = "example-label";
    second.textContent = "Try one of these:";
    const examples = document.createElement("div");
    examples.className = "examples";
    [
      ["Look around", "look around"],
      ["Take the coin purse", "take the old coin purse"],
      ["Go upstairs", "go up"],
    ].forEach(([label, command]) => {
      const button = document.createElement("button");
      button.type = "button";
      button.className = "example-command";
      button.textContent = label;
      button.dataset.command = command;
      examples.append(button);
    });
    entry.append(first, second, examples);
    storyLog.append(entry);
  }

  function renderState() {
    if (!state || !world) return;
    const room = world.rooms[state.room];
    document.querySelector("#room-name").textContent = room?.name || state.room;
    document.querySelector("#room-description").textContent = room?.description || "";
    document.querySelector("#health-value").textContent = `${state.health} / 10`;
    document.querySelector("#coins-value").textContent = `${state.coins}`;
    document.querySelector("#status-value").textContent = state.status;
    const inventory = document.querySelector("#inventory-list");
    inventory.replaceChildren();
    document.querySelector("#inventory-count").textContent =
      `${state.inventory.length} / ${world.inventory_limit}`;
    if (!state.inventory.length) {
      const empty = document.createElement("li");
      empty.className = "empty-inventory";
      empty.textContent = "Nothing carried yet.";
      inventory.append(empty);
    } else {
      state.inventory.forEach((itemId) => {
        const row = document.createElement("li");
        row.textContent = world.items[itemId]?.name || itemId;
        inventory.append(row);
      });
    }

    const ended = state.status === "won" || state.status === "lost";
    ending.hidden = !ended;
    if (ended) {
      ending.textContent = state.status === "won"
        ? "The beacon shines again. The house is safe, and your adventure is complete."
        : "Your strength has run out. The house is quiet now; begin a new game when you are ready.";
    }
    input.disabled = busy || ended;
    sendButton.disabled = busy || ended;
    saveButton.disabled = !sessionId || busy;
    loadButton.disabled = !sessionId || busy;
  }

  function renderScene(scene) {
    roomItems.replaceChildren();
    roomExits.replaceChildren();
    shopStock.replaceChildren();

    if (!scene) {
      const empty = document.createElement("li");
      empty.className = "scene-empty";
      empty.textContent = "Room details are unavailable.";
      roomItems.append(empty);
      shopGuide.hidden = true;
      return;
    }

    if (scene.items.length) {
      scene.items.forEach((item) => {
        const row = document.createElement("li");
        if (item.portable) {
          const button = document.createElement("button");
          button.type = "button";
          button.className = "scene-command";
          button.dataset.command = `take ${item.name}`;
          button.textContent = `Take ${item.name}`;
          row.append(button);
        } else {
          row.textContent = `${item.name} (too large to carry)`;
        }
        roomItems.append(row);
      });
    } else {
      const empty = document.createElement("li");
      empty.className = "scene-empty";
      empty.textContent = "No items here.";
      roomItems.append(empty);
    }

    if (scene.exits.length) {
      scene.exits.forEach((exit) => {
        const button = document.createElement("button");
        button.type = "button";
        button.className = exit.locked ? "scene-command is-locked" : "scene-command";
        button.disabled = exit.locked;
        button.textContent = exit.locked
          ? `${exit.direction} to ${exit.destination} — locked (${exit.key})`
          : `Go ${exit.direction} — ${exit.destination}`;
        if (!exit.locked) button.dataset.command = `go ${exit.direction}`;
        roomExits.append(button);
      });
    } else {
      const empty = document.createElement("span");
      empty.className = "scene-empty";
      empty.textContent = "No exits.";
      roomExits.append(empty);
    }

    shopGuide.hidden = !scene.shopkeeper;
    if (scene.shopkeeper) {
      shopTitle.textContent = `${scene.shopkeeper.name}'s stock`;
      if (scene.shopkeeper.stock.length) {
        scene.shopkeeper.stock.forEach((item) => {
          const row = document.createElement("li");
          row.textContent = `${item.name} — ${item.price} coins`;
          shopStock.append(row);
        });
      } else {
        const empty = document.createElement("li");
        empty.className = "scene-empty";
        empty.textContent = "Nothing for sale right now.";
        shopStock.append(empty);
      }
    }
  }

  async function refreshScene() {
    try {
      const scene = await request(`/api/scene/${encodeURIComponent(sessionId)}`);
      renderScene(scene);
    } catch {
      renderScene(null);
    }
  }

  function showThinking() {
    busy = true;
    thinking.hidden = false;
    errorPanel.hidden = true;
    newButton.disabled = true;
    saveButton.disabled = true;
    loadButton.disabled = true;
    input.disabled = true;
    sendButton.disabled = true;
    const started = performance.now();
    thinkingLabel.textContent = "The storyteller is thinking… 0.0s";
    const timer = window.setInterval(() => {
      thinkingLabel.textContent =
        `The storyteller is thinking… ${((performance.now() - started) / 1000).toFixed(1)}s`;
    }, 100);
    return () => {
      window.clearInterval(timer);
      busy = false;
      thinking.hidden = true;
      newButton.disabled = false;
      renderState();
      input.focus();
    };
  }

  function showError(error) {
    const detail = error instanceof Error ? error.message : String(error || "");
    let message = "The request could not be completed. Try again.";
    let status = "Request failed.";
    if (error instanceof TypeError) {
      message = "The game server is not responding. Start it, then retry.";
      status = "Cannot reach the game server.";
    } else if (detail.toLowerCase().includes("local storyteller")) {
      message = "The local storyteller is unavailable. Start Ollama or switch to mock mode, then retry.";
      status = "Local storyteller unavailable.";
    }
    errorPanel.hidden = false;
    errorPanel.querySelector("span").textContent = message;
    setConnection(status, true);
  }

  async function startNewGame() {
    const finish = showThinking();
    try {
      sessionId = `game-${crypto.randomUUID ? crypto.randomUUID() : Date.now()}`;
      const response = await request("/api/new", {
        method: "POST",
        body: JSON.stringify({ session_id: sessionId }),
      });
      localStorage.setItem("hearthlight-session", sessionId);
      state = response.state;
      appendIntro();
      await refreshScene();
      renderState();
      setConnection("Ready to play.");
    } catch (error) {
      showError(error);
    } finally {
      finish();
    }
  }

  async function sendTurn(command, echo = true) {
    const text = (command || input.value).trim();
    if (!text || !sessionId || busy || (state && state.status !== "playing")) return;
    lastInput = text;
    if (echo) appendEntry("story-player", text);
    input.value = "";
    const finish = showThinking();
    try {
      const response = await request("/api/turn", {
        method: "POST",
        body: JSON.stringify({ session_id: sessionId, input: text }),
      });
      state = response.state;
      await refreshScene();
      const rejected = response.actions.some((action) => !action.valid);
      const className = response.needs_clarification
        ? "story-clarification"
        : rejected ? "story-rejected" : "story-narration";
      appendEntry(className, response.narration);
      await refreshDebug();
      setConnection(state.status === "playing" ? "Your turn." : "Adventure complete.");
      renderState();
    } catch (error) {
      showError(error);
    } finally {
      finish();
    }
  }

  async function refreshDebug() {
    if (!sessionId) return;
    try {
      const data = await request(`/api/debug/${encodeURIComponent(sessionId)}`);
      const turn = data.last_turn;
      document.querySelector("#debug-raw").textContent =
        turn?.raw_model_outputs?.length
          ? turn.raw_model_outputs.join("\n\n--- next model call ---\n\n")
          : "No model output (mock mode or no model call).";
      document.querySelector("#debug-parsed").textContent =
        JSON.stringify(turn?.parsed_actions || [], null, 2);
      document.querySelector("#debug-validation").textContent =
        JSON.stringify(turn?.validation_results || [], null, 2);
      document.querySelector("#debug-timings").textContent =
        JSON.stringify(turn?.timings || {}, null, 2);
    } catch {
      document.querySelector("#debug-raw").textContent = "Debug details are unavailable.";
    }
  }

  async function saveGame() {
    if (!sessionId || busy) return;
    try {
      await request("/api/save", {
        method: "POST",
        body: JSON.stringify({ session_id: sessionId }),
      });
      setConnection("Progress saved.");
    } catch (error) {
      showError(error);
    }
  }

  async function loadGame() {
    if (!sessionId || busy) return;
    try {
      const response = await request("/api/load", {
        method: "POST",
        body: JSON.stringify({ session_id: sessionId }),
      });
      state = response.state;
      await refreshScene();
      appendEntry("story-narration", "Your saved adventure is ready to continue.");
      renderState();
      setConnection("Saved progress loaded.");
      input.focus();
    } catch (error) {
      showError(error);
    }
  }

  async function boot() {
    try {
      world = await request("/api/world");
      sessionId = localStorage.getItem("hearthlight-session");
      if (sessionId) {
        try {
          const current = await request(`/api/debug/${encodeURIComponent(sessionId)}`);
          state = current.state;
          await refreshScene();
          appendEntry("story-narration", "Welcome back. Your adventure is ready.");
          await refreshDebug();
          setConnection("Your saved session is ready.");
          renderState();
          return;
        } catch {
          localStorage.removeItem("hearthlight-session");
          sessionId = null;
        }
      }
      appendIntro();
      await startNewGame();
    } catch (error) {
      showError(error);
    }
  }

  form.addEventListener("submit", (event) => {
    event.preventDefault();
    sendTurn();
  });
  storyLog.addEventListener("click", (event) => {
    const button = event.target.closest("[data-command]");
    if (button) sendTurn(button.dataset.command);
  });
  document.querySelector(".state-card").addEventListener("click", (event) => {
    const button = event.target.closest("[data-command]");
    if (button) sendTurn(button.dataset.command);
  });
  newButton.addEventListener("click", startNewGame);
  saveButton.addEventListener("click", saveGame);
  loadButton.addEventListener("click", loadGame);
  retryButton.addEventListener("click", () => sendTurn(lastInput, false));
  debugToggle.addEventListener("click", () => {
    const expanded = debugToggle.getAttribute("aria-expanded") === "true";
    debugToggle.setAttribute("aria-expanded", String(!expanded));
    debugPanel.hidden = expanded;
    debugToggle.textContent = expanded ? "Show debug" : "Hide debug";
  });

  boot();
})();
