import { addDays, api, ask, attempt, button, dialog, field, fmt, h, iso, parseDay, toast } from "./ui.js";
import { t } from "./i18n.js";

const dateLabel = (day) => fmt(parseDay(day), { weekday: "short", day: "numeric", month: "numeric" });
const planPath = (meal, day) => `meals/${meal.id}/days/${day}`;

// Ohne Tag (Einstellungen): nur die Sammlung verwalten, nichts einplanen.
export function editMeal(day, meal) {
  const title = h("input", { value: meal?.title || "", required: true, maxLength: 100, placeholder: t("meals.mealExample") });
  const rows = h("div", { className: "ingredients" });
  // Beim Tippen auf eine Schaltfläche darf die Bildschirmtastatur den Dialog nicht vor dem Klick verschieben.
  const keepFocus = (e) => {
    if (document.body.classList.contains("typing") && e.target.closest("button")) e.preventDefault();
  };
  const add = button(t("meals.addIngredient"), () => append("").focus());
  function append(value) {
    const input = h("input", { value, maxLength: 200, placeholder: t("meals.ingredientExample"), "aria-label": t("meals.ingredient") });
    const row = h("div", { className: "add" }, input, button("×", () => {
      row.remove();
      add.disabled = false;
    }, { "aria-label": t("meals.removeIngredient") }));
    rows.append(row);
    add.disabled = rows.childElementCount >= 100;
    return input;
  }
  for (const value of meal?.ingredients.length ? meal.ingredients : [""]) append(value);
  const save = h("button", { className: "primary" }, meal || !day ? t("common.save") : t("meals.saveAndPlan"));
  const el = dialog(meal ? t("meals.editTitle") : day ? t("meals.newFor", { day: dateLabel(day) }) : t("meals.new"), h("form", { onmousedown: keepFocus, onsubmit: async (e) => {
    e.preventDefault();
    if (save.disabled) return;
    const ingredients = [...rows.querySelectorAll("input")].map((i) => i.value.trim()).filter(Boolean);
    save.disabled = true;
    if (await attempt(() => api(meal ? "PUT" : "POST", meal ? "meals/" + meal.id : day ? "meals?day=" + day : "meals",
      { title: title.value, ingredients }))) el.close();
    save.disabled = false;
  } }, field(t("meals.meal"), title), h("b", {}, t("meals.ingredients")), rows, add,
  meal && h("small", {}, t("meals.editHint")),
  !day && meal ? h("div", { className: "row end" }, button(t("common.delete"), async () => {
    if (await removeMeal(meal)) el.close();
  }, { className: "danger" }), save) : save));
  return el;
}

const removeMeal = async (meal) => await ask(t("meals.confirmDelete", { title: meal.title }), t("common.delete"))
  && attempt(() => api("DELETE", "meals/" + meal.id));

function chooseMeal(day, recipes) {
  const el = dialog(t("meals.planFor", { day: dateLabel(day) }), [
    button(t("meals.addNew"), () => { el.close(); editMeal(day); }, { className: "primary" }),
    recipes.length > 0 && h("div", { className: "results" }, recipes.map((meal) =>
      h("div", { className: "recipe" },
        button(meal.title, async () => {
          if (await attempt(() => api("PUT", planPath(meal, day)))) el.close();
        }, { disabled: meal.days.includes(day) }),
        button("×", async () => {
          if (await removeMeal(meal)) el.close();
        }, { className: "icon danger", "aria-label": t("meals.deleteEverywhere", { title: meal.title }) }))))
  ]);
}

async function preview(meal, day) {
  const list = await api("GET", "shopping");
  const pending = new Set(list.filter((item) => !item.done).map((item) => item.title.toLowerCase()));
  const selected = () => boxes.filter((box) => box.checked).map((box) => box.value);
  const submit = button("", async () => {
    submit.disabled = true;
    if (!await attempt(async () => {
      const { added } = await api("POST", "shopping", selected());
      toast(added ? t("meals.added", { count: added }) : t("meals.allListed"));
      el.close();
    })) update();
  }, { className: "primary" });
  function update() {
    const count = selected().length;
    submit.textContent = t("meals.toShopping", { selected: count });
    submit.disabled = !count;
  }
  const seen = new Set();
  const boxes = [];
  for (const value of meal.ingredients) {
    const key = value.toLowerCase();
    if (seen.has(key)) continue;
    seen.add(key);
    const disabled = pending.has(key);
    boxes.push(h("input", { type: "checkbox", value, disabled, checked: !disabled, onchange: update }));
  }
  update();
  const el = dialog(meal.title, [
    boxes.length ? [
      h("p", {}, t("meals.missing")),
      h("div", { className: "checks" }, boxes.map((box) => h("label", {}, box, h("span", {}, box.value),
        box.disabled && h("small", {}, t("meals.listed"))))),
      submit
    ] : h("p", {}, t("meals.noIngredients")),
    h("div", { className: "row" },
      button(boxes.length ? t("meals.edit") : t("meals.addIngredients"), () => { el.close(); editMeal(day, meal); }),
      button(t("meals.unplan"), async () => {
        if (await attempt(() => api("DELETE", planPath(meal, day)))) el.close();
      }, { className: "danger" }))
  ], "meal-preview");
}

export function meals(config, redraw) {
  let offset = 0;
  const move = (weeks) => () => { offset = weeks; redraw(); };
  return async () => {
    const start = addDays(new Date(), offset * 7);
    const recipes = await api("GET", "meals?start=" + iso(start));
    const days = Array.from({ length: 7 }, (_, i) => iso(addDays(start, i)));
    return [
      h("header", {}, h("h2", {}, t("widgets.meals")), h("div", { className: "nav" },
        button("‹", move(offset - 1), { "aria-label": t("meals.previousWeek") }),
        button(t("common.today"), move(0), { disabled: !offset }),
        button("›", move(offset + 1), { "aria-label": t("meals.nextWeek") }))),
      h("div", { className: "plan scroll" }, days.map((day, i) => {
        const planned = recipes.filter((meal) => meal.days.includes(day));
        const choose = () => chooseMeal(day, recipes);
        const label = !offset && !i ? t("common.today") : dateLabel(day);
        return h("div", { className: "plan-day" }, h("b", {}, label),
          planned.length ? h("div", {}, planned.map((meal) =>
            button(meal.title, () => attempt(() => preview(meal, day)), { title: t("meals.showIngredients") })))
            : button(t("meals.plan"), choose, { className: "free-slot" }),
          button("+", choose, { "aria-label": t("meals.addMeal", { day: label }) }));
      }))
    ];
  };
}
