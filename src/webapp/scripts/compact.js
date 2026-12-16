/*
=============================================
Compact layout
=============================================
The sections of a page fill columns, descriptions show as a tip when a setting is pointed at, and
the bar at the bottom can switch profiles. Nothing here runs in the other layouts.
*/

/* Sections of different heights are packed into columns: the grid has 1px rows and each section spans its own height */
const PACKED_PANELS = ".sub-tab-panel, .planter-tab";
const sectionSizes = new ResizeObserver((entries) => {
  for (const { target } of entries) {
    const height = Math.ceil(target.getBoundingClientRect().height);
    if (height) target.style.gridRowEnd = `span ${height + Math.ceil(parseFloat(getComputedStyle(target).marginBottom) || 0)}`;
  }
});

function packSections(panel) {
  const sections = Array.from(panel.children).filter((child) => !child.matches("script, style, .modal-overlay"));
  //a page that is one section (or wraps its sections in mode panels) is left as it is
  const packed = sections.length > 1 && !panel.querySelector(":scope > .planter-tab");
  panel.classList.toggle("packed", packed);
  if (packed) sections.forEach((section) => sectionSizes.observe(section));
}

/* Tip with a setting's description. The text stays in the page, so search and screen readers still have it. */
const TIP_DELAY = 250;

function settingDescription(target) {
  const row = target.closest?.(".standard-container form, .standard-container form ~ div, .multi-checklist-row");
  const label = row?.querySelector("label:not(.checkbox-container)");
  const text = label?.nextElementSibling;
  if (!row || text?.tagName !== "P" || !text.textContent.trim() || target.closest(".select-menu")) return null;
  return { row, label, html: text.innerHTML };
}

function initSettingTips() {
  const tip = document.createElement("div");
  tip.className = "setting-tip";
  tip.hidden = true;
  document.body.append(tip);
  let timer;
  let shownFor = null;

  const hide = () => {
    clearTimeout(timer);
    tip.hidden = true;
    shownFor = null;
  };
  const show = ({ row, label, html }) => {
    tip.innerHTML = html;
    tip.hidden = false;
    const box = label.getBoundingClientRect();
    const size = tip.getBoundingClientRect();
    tip.style.left = `${Math.max(6, Math.min(box.left, innerWidth - size.width - 6))}px`;
    //above when there is no room below, so the tip never covers the control being used
    const below = row.getBoundingClientRect().bottom + 4;
    tip.style.top = `${below + size.height > innerHeight - 6 ? Math.max(6, row.getBoundingClientRect().top - size.height - 4) : below}px`;
  };
  const start = (target, delay) => {
    const description = settingDescription(target);
    if (description?.row === shownFor) return;
    hide();
    if (!description) return;
    shownFor = description.row;
    timer = setTimeout(show, delay, description);
  };

  document.addEventListener("mouseover", (event) => start(event.target, TIP_DELAY));
  document.addEventListener("focusin", (event) => {
    if (event.target.matches(":focus-visible")) start(event.target, TIP_DELAY);
  });
  document.addEventListener("mousedown", hide);
  document.addEventListener("keydown", hide);
  document.addEventListener("scroll", hide, true);
}

/* Clicking a setting's name ticks its box */
function initLabelClicks() {
  document.addEventListener("click", (event) => {
    const label = event.target.closest?.(".standard-container form label:not(.checkbox-container, [for])");
    const boxes = label?.closest("form").querySelectorAll(".checkbox-container input");
    if (boxes?.length === 1 && !label.contains(boxes[0]) && !boxes[0].disabled) boxes[0].click();
  });
}

/* Profile picker in the bottom bar */
function showStatusProfiles(profiles, current) {
  const select = document.getElementById("status-profile");
  select.replaceChildren(...profiles.map((name) => new Option(name, name, false, name === current)));
}

async function initStatusProfile() {
  const select = document.getElementById("status-profile");
  const refresh = async () => showStatusProfiles(await eel.listProfiles()(), await eel.getCurrentProfile()());
  select.addEventListener("change", async () => {
    const name = select.value;
    select.disabled = true;
    await switchToProfile(name);
    await refresh();
    select.disabled = false;
    if (select.value !== name) alert(document.getElementById("create-profile-status")?.textContent.trim() || `Could not switch to ${name}.`);
  });
  await refresh();
}

if (compactNav) {
  initSettingTips();
  initLabelClicks();
  initStatusProfile();
  //tabs load one by one, and some add sections later
  new MutationObserver((changes) => {
    const panels = new Set();
    for (const { target, addedNodes } of changes) {
      if (target.matches(PACKED_PANELS)) panels.add(target);
      for (const node of addedNodes) if (node.querySelectorAll) node.querySelectorAll(PACKED_PANELS).forEach((panel) => panels.add(panel));
    }
    panels.forEach(packSections);
  }).observe(document.querySelector(".main-content-container"), { childList: true, subtree: true });
  //a tab can finish loading before this script does
  document.querySelectorAll(PACKED_PANELS).forEach(packSections);
}
