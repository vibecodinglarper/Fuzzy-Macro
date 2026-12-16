/*
=============================================
Gather table (compact layout)
=============================================
One row per gather field with the settings people change most. Picking a row shows its other settings below.
A cell writes to the matching control in those settings and runs that control's own save, so the pattern
presets, limits and error messages work the same as in the other layouts.
*/

const GATHER_TABLE_COLUMNS = [
  { id: "field_enable", title: "On" },
  { id: "field", title: "Field" },
  { id: "shape", title: "Pattern" },
  { id: "size", title: "Size" },
  { id: "width", title: "Width" },
  { id: "mins", title: "Mins" },
  { id: "backpack", title: "Pack %" },
  { id: "return", title: "To Hive By" },
  { id: "start_location", title: "Start" },
  { id: "distance", title: "Dist" },
];
const GATHER_TABLE_GROUPS = [["Field", 3], ["Pattern", 3], ["Until", 3], ["Sprinkler", 2], ["", 1]];

//picking rows and saving cells run one after another, so a cell is never saved into the row that was open before it
let gatherTableQueue = Promise.resolve();
function queueGatherTable(step) {
  gatherTableQueue = gatherTableQueue.then(step).catch((error) => console.error("Gather table:", error));
  return gatherTableQueue;
}

function selectGatherRow(entry) {
  return queueGatherTable(async () => {
    if (Number(fieldNo) !== entry) await switchGatherTab(document.getElementById(`field-${entry}`));
  });
}

function saveGatherCell(entry, id, cell) {
  const value = cell.type === "checkbox" ? cell.checked : cell.value;
  return queueGatherTable(async () => {
    if (Number(fieldNo) !== entry) await switchGatherTab(document.getElementById(`field-${entry}`));
    const control = document.getElementById(id);
    if (control.type === "checkbox") control.checked = value;
    else if (control.classList.contains("custom-select")) setDropdownValue(control, value);
    else control.value = value;

    if (id === "shape") return saveFieldPatternChange();
    if (id !== "field_enable" && id !== "field") return saveField();
    await (id === "field" ? loadAndSaveField(control) : updateFieldEnable(control));
    await refreshGatherTable();
  });
}

function buildGatherTableCell(id) {
  const control = document.getElementById(id);
  let cell;
  if (control.classList.contains("custom-select")) {
    cell = document.createElement("select");
    if (id !== "shape") {
      cell.append(...Array.from(control.querySelectorAll(".option"), (option) => new Option(option.textContent.trim(), option.dataset.value)));
    }
  } else {
    cell = document.createElement("input");
    cell.type = control.type;
    if (control.type === "text") {
      cell.className = "textbox";
      Object.assign(cell.dataset, { inputType: control.dataset.inputType, inputLimit: control.dataset.inputLimit });
      cell.onkeypress = (event) => textboxRestriction(cell, event);
    }
  }
  cell.dataset.column = id;
  return cell;
}

function buildGatherRow(entry) {
  const row = document.createElement("tr");
  row.dataset.entry = entry;
  row.insertCell().textContent = entry;
  for (const { id, title } of GATHER_TABLE_COLUMNS) {
    const cell = buildGatherTableCell(id);
    cell.setAttribute("aria-label", `Field ${entry} ${title}`);
    row.insertCell().append(cell);
  }
  const remove = document.createElement("button");
  remove.className = "gather-table-remove";
  remove.textContent = "×";
  remove.title = "Remove this field";
  remove.setAttribute("aria-label", `Remove field ${entry}`);
  row.insertCell().append(remove);
  return row;
}

//an option list is only replaced when it changed, so an open menu isn't closed under the user
function setGatherTablePatterns(select, options) {
  const key = JSON.stringify(options);
  if (select.dataset.options === key) return;
  select.dataset.options = key;
  select.replaceChildren(...options.map(([label, value]) => new Option(label, value)));
}

async function refreshGatherTable() {
  const body = document.querySelector("#gather-table tbody");
  if (!body) return;
  const settings = await loadSettings();
  const entries = await Promise.all(settings.fields.map((_, i) => eel.loadGatherEntry(i)()));
  while (body.rows.length > entries.length) body.lastElementChild.remove();
  while (body.rows.length < entries.length) body.append(buildGatherRow(body.rows.length + 1));

  entries.forEach((entry, i) => {
    const row = body.rows[i];
    const shape = String(entry.shape || "").toLowerCase();
    const controls = gatherPatternMetadata[entry.shape]?.controls;
    row.classList.toggle("active", Number(fieldNo) === i + 1);
    row.classList.toggle("off", !settings.fields_enabled[i]);
    row.querySelector(".gather-table-remove").disabled = entries.length <= MIN_GATHER_FIELD_COUNT;
    setGatherTablePatterns(
      row.querySelector('[data-column="shape"]'),
      gatherPatternOptions(settings.fields[i], shape).map((pattern) => [pattern.label || pattern.name, pattern.value.toLowerCase()])
    );
    const values = { ...entry, field_enable: settings.fields_enabled[i], field: settings.fields[i] };
    for (const { id } of GATHER_TABLE_COLUMNS) {
      const cell = row.querySelector(`[data-column="${id}"]`);
      //text being typed is saved when the box is left
      if (cell.type === "text" && cell === document.activeElement) continue;
      if (cell.type === "checkbox") cell.checked = Boolean(values[id]);
      else {
        const value = String(values[id] ?? "");
        cell.value = cell.tagName === "SELECT" ? value.trim().toLowerCase() : value;
        //a saved pattern whose file is gone is shown as it is, not as another pattern
        if (cell.tagName === "SELECT" && cell.selectedIndex < 0 && value) {
          cell.add(new Option(`${value} (not found)`, value.trim().toLowerCase(), true, true));
          delete cell.dataset.options;
        }
      }
      if (id === "size" || id === "width") cell.disabled = controls != null && !controls.includes(id);
      if (id === "mins" || id === "backpack") cell.disabled = Boolean(entry.infinite_gather);
      if (id === "distance") cell.disabled = String(entry.start_location).toLowerCase() === "center";
    }
  });
}

function buildGatherTable() {
  const page = document.querySelector("#gather-placeholder .page");
  if (!page || document.getElementById("gather-table")) return;
  page.insertAdjacentHTML(
    "afterbegin",
    `<table id="gather-table" class="gather-table">
      <thead>
        <tr>${GATHER_TABLE_GROUPS.map(([title, span]) => `<th colspan="${span}">${title}</th>`).join("")}</tr>
        <tr><th></th>${GATHER_TABLE_COLUMNS.map(({ title }) => `<th>${title}</th>`).join("")}<th></th></tr>
      </thead>
      <tbody></tbody>
    </table>`
  );
  //the settings in the table are left out of the list below it
  for (const { id } of GATHER_TABLE_COLUMNS) document.getElementById(id).closest("form").classList.add("in-gather-table");

  $("#gather-table")
    .on("mousedown focusin", "tbody tr", (event) => {
      if (!event.target.closest(".gather-table-remove")) selectGatherRow(Number(event.currentTarget.dataset.entry));
    })
    .on("change", "[data-column]", (event) => {
      const cell = event.currentTarget;
      saveGatherCell(Number(cell.closest("tr").dataset.entry), cell.dataset.column, cell);
    })
    .on("click", ".gather-table-remove", (event) => {
      const entry = Number(event.currentTarget.closest("tr").dataset.entry);
      const name = document.querySelector(`#gather-table tr[data-entry="${entry}"] [data-column="field"]`).selectedOptions[0]?.textContent;
      if (!confirm(`Remove field ${entry} (${name}) and its settings?`)) return;
      runFieldOperation(() => queueGatherTable(() => removeGatherField(entry)));
    });
}

//where a search result for a setting in the table goes: the cell in the row that is open
function gatherTableCell(row) {
  if (!row.classList.contains("in-gather-table")) return null;
  const id = row.querySelector(GATHER_TABLE_COLUMNS.map((column) => `#${column.id}`).join(","))?.id;
  return document.querySelector(`#gather-table tr.active [data-column="${id}"]`);
}
