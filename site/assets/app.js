(() => {
  const base = document.documentElement.dataset.base || "";
  const storagePrefix = "moj-receptar:";

  function readJson(key, fallback) {
    try { return JSON.parse(localStorage.getItem(storagePrefix + key)) ?? fallback; }
    catch { return fallback; }
  }
  function writeJson(key, value) {
    try { localStorage.setItem(storagePrefix + key, JSON.stringify(value)); } catch {}
  }

  // Vyhľadávanie a kategórie
  const search = document.querySelector("#recipe-search");
  const cards = [...document.querySelectorAll(".recipe-card")];
  const chips = [...document.querySelectorAll(".category-chip")];
  const count = document.querySelector("#recipe-count");
  const empty = document.querySelector("#empty-state");
  let category = "all";

  function normalize(value) {
    return String(value || "").normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase();
  }
  function filterRecipes() {
    const query = normalize(search?.value);
    let visible = 0;
    cards.forEach((card) => {
      const haystack = normalize(card.dataset.search);
      const categories = (card.dataset.categories || "").split("|");
      const matches = (!query || haystack.includes(query)) && (category === "all" || categories.includes(category));
      card.hidden = !matches;
      if (matches) visible += 1;
    });
    if (count) count.textContent = visible === 1 ? "1 recept" : `${visible} receptov`;
    if (empty) empty.hidden = visible !== 0;
  }
  search?.addEventListener("input", filterRecipes);
  chips.forEach((chip) => chip.addEventListener("click", () => {
    chips.forEach((item) => item.classList.remove("is-active"));
    chip.classList.add("is-active");
    category = chip.dataset.category || "all";
    filterRecipes();
  }));

  // Obľúbené
  const favorites = new Set(readJson("favorites", []));
  document.querySelectorAll("[data-favorite]").forEach((button) => {
    const slug = button.dataset.favorite;
    const render = () => {
      const active = favorites.has(slug);
      button.classList.toggle("is-favorite", active);
      button.textContent = active ? "♥" : "♡";
      button.setAttribute("aria-label", active ? "Odstrániť z obľúbených" : "Pridať medzi obľúbené");
    };
    render();
    button.addEventListener("click", () => {
      favorites.has(slug) ? favorites.delete(slug) : favorites.add(slug);
      writeJson("favorites", [...favorites]);
      render();
    });
  });

  // Zaškrtávanie ingrediencií
  const recipe = document.querySelector("[data-recipe-slug]");
  const recipeSlug = recipe?.dataset.recipeSlug;
  if (recipeSlug) {
    const checked = new Set(readJson(`checked:${recipeSlug}`, []));
    document.querySelectorAll(".ingredient-item input[type='checkbox']").forEach((input, index) => {
      input.checked = checked.has(index);
      input.closest(".ingredient-item")?.classList.toggle("is-checked", input.checked);
      input.addEventListener("change", () => {
        input.checked ? checked.add(index) : checked.delete(index);
        input.closest(".ingredient-item")?.classList.toggle("is-checked", input.checked);
        writeJson(`checked:${recipeSlug}`, [...checked]);
      });
    });
  }

  // Prepočet porcií
  const servingsValue = document.querySelector("[data-servings-value]");
  const baseServings = Number(recipe?.dataset.baseServings || 1);
  let servings = baseServings;
  function formatAmount(value) {
    if (!Number.isFinite(value)) return "";
    if (Math.abs(value - Math.round(value)) < 0.001) return String(Math.round(value));
    return value.toLocaleString("sk-SK", { maximumFractionDigits: 2 });
  }
  function updateAmounts() {
    if (servingsValue) servingsValue.textContent = String(servings);
    document.querySelectorAll("[data-base-amount]").forEach((node) => {
      const original = Number(node.dataset.baseAmount);
      if (Number.isFinite(original)) node.textContent = formatAmount(original * servings / baseServings);
    });
  }
  document.querySelector("[data-servings-minus]")?.addEventListener("click", () => {
    servings = Math.max(1, servings - 1); updateAmounts();
  });
  document.querySelector("[data-servings-plus]")?.addEventListener("click", () => {
    servings = Math.min(30, servings + 1); updateAmounts();
  });

  // Kopírovanie ingrediencií
  document.querySelector("[data-copy-ingredients]")?.addEventListener("click", async (event) => {
    const lines = [...document.querySelectorAll(".ingredient-item")].map((item) => item.innerText.trim().replace(/\n+/g, " "));
    try {
      await navigator.clipboard.writeText(lines.join("\n"));
      const button = event.currentTarget;
      const old = button.textContent;
      button.textContent = "Skopírované";
      setTimeout(() => button.textContent = old, 1600);
    } catch {}
  });

  // Zdieľanie
  document.querySelector("[data-share]")?.addEventListener("click", async () => {
    const data = { title: document.title, url: location.href };
    if (navigator.share) await navigator.share(data).catch(() => {});
    else await navigator.clipboard?.writeText(location.href).catch(() => {});
  });

  // Kuchynský režim + Wake Lock
  let wakeLock = null;
  async function setKitchenMode(enabled) {
    document.body.classList.toggle("kitchen-mode", enabled);
    try {
      if (enabled && "wakeLock" in navigator) wakeLock = await navigator.wakeLock.request("screen");
      if (!enabled && wakeLock) { await wakeLock.release(); wakeLock = null; }
    } catch {}
  }
  document.querySelector("[data-kitchen-toggle]")?.addEventListener("click", () => setKitchenMode(true));
  document.body.addEventListener("click", (event) => {
    if (document.body.classList.contains("kitchen-mode") && event.target === document.body) setKitchenMode(false);
  });
  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && document.body.classList.contains("kitchen-mode")) setKitchenMode(false);
  });
})();
