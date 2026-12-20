import { api, request } from "./api-client.js";

const $ = (id) => document.getElementById(id);
const maxHashes = 5000;
const pageSize = 20;

export function createCollectionBasket({
  getSelected,
  getRows,
  select,
  toast,
}) {
  const items = new Map();
  let imported = [],
    page = 0,
    working = false;
  function render() {
    $("basket-count").textContent = items.size;
    const matches = [...items.values()];
    const missing = matches.filter((item) => item.status === "missing").length;
    const ambiguous = matches.filter(
      (item) => item.status === "ambiguous",
    ).length;
    $("basket-status").textContent = items.size
      ? `${items.size} MD5 · ${matches.length - missing - ambiguous} в каталоге · ${missing} отсутствуют · ${ambiguous} неоднозначны`
      : "Выбери карты для экспорта.";
    const pages = Math.max(1, Math.ceil(matches.length / pageSize));
    page = Math.min(page, pages - 1);
    $("basket-items").replaceChildren(
      ...matches.slice(page * pageSize, (page + 1) * pageSize).map((match) => {
        const item = document.createElement("div");
        item.className = "basket-item";
        const title = document.createElement(match.row ? "button" : "span");
        title.textContent = match.row
          ? `${match.row.title || "Без названия"} [${match.row.version}]`
          : `${match.status === "ambiguous" ? "Неоднозначный" : "Нет в каталоге"}: ${match.md5}`;
        if (match.row) title.onclick = () => select(match.row);
        const remove = document.createElement("button");
        remove.textContent = "×";
        remove.setAttribute(
          "aria-label",
          `Убрать ${match.row?.title || match.md5} из подборки`,
        );
        remove.onclick = () => {
          items.delete(match.md5);
          render();
        };
        item.append(title, remove);
        return item;
      }),
    );
    $("basket-pager").hidden = pages <= 1;
    $("basket-prev").disabled = page === 0;
    $("basket-next").disabled = page + 1 >= pages;
    $("basket-page").textContent = `${page + 1} / ${pages}`;
    $("basket-add-map").disabled = working || !getSelected()?.md5;
    $("basket-add-results").disabled =
      working || !getRows().some((row) => row.md5);
    for (const id of ["basket-lazer", "basket-stable", "basket-clear"])
      $(id).disabled = working || !items.size;
    $("basket-import").disabled = working;
    $("basket-import-apply").disabled = working || !imported.length;
  }
  function add(matches) {
    if (
      new Set([...items.keys(), ...matches.map((match) => match.md5)]).size >
      maxHashes
    ) {
      toast(`Одна подборка поддерживает до ${maxHashes} MD5.`);
      return false;
    }
    for (const match of matches) items.set(match.md5, match);
    render();
    return true;
  }
  function addRows(rows) {
    add(
      rows
        .filter((row) => row?.md5)
        .map((row) => ({ md5: row.md5, status: "matched", row })),
    );
  }
  $("basket-add-map").onclick = () => addRows([getSelected()]);
  $("basket-add-results").onclick = () => addRows(getRows());
  $("basket-prev").onclick = () => {
    page--;
    render();
  };
  $("basket-next").onclick = () => {
    page++;
    render();
  };
  $("basket-clear").onclick = () => {
    items.clear();
    page = 0;
    render();
  };
  $("basket-import").onclick = () => $("basket-file").click();
  $("basket-file").onchange = async (event) => {
    const file = event.target.files[0];
    event.target.value = "";
    if (!file || working) return;
    imported = [];
    $("basket-import-options").hidden = true;
    working = true;
    render();
    try {
      if (file.size > 2 * 1024 * 1024)
        throw Error("collection.db больше 2 MiB");
      const result = await request("/lab/api/collections/read", {
        method: "POST",
        headers: { "Content-Type": "application/octet-stream" },
        body: file,
      });
      imported = result.collections;
      $("basket-import-select").replaceChildren(
        ...imported.map((entry, index) => {
          const option = document.createElement("option");
          option.value = index;
          option.textContent = `${entry.name || "Без названия"} · ${entry.hashes.length}`;
          return option;
        }),
      );
      $("basket-import-options").hidden = !imported.length;
      if (!imported.length) toast("В файле нет коллекций.");
    } catch (error) {
      toast(error.message);
    } finally {
      working = false;
      render();
    }
  };
  $("basket-import-apply").onclick = async () => {
    if (working) return;
    const entry = imported[Number($("basket-import-select").value)];
    if (!entry) return;
    working = true;
    render();
    try {
      const matches = entry.hashes.length
        ? await api("/collections/resolve", { hashes: entry.hashes })
        : [];
      const wasEmpty = !items.size;
      if (add(matches) && wasEmpty && entry.name)
        $("basket-name").value = entry.name;
    } catch (error) {
      toast(error.message);
    } finally {
      working = false;
      render();
    }
  };
  async function download(target) {
    if (working || !items.size) return;
    const name = $("basket-name").value;
    if (!name.trim()) {
      toast("Укажи название подборки.");
      return;
    }
    working = true;
    render();
    try {
      const response = await fetch(
        `/lab/api/collections/export?target=${target}`,
        {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ name, hashes: [...items.keys()] }),
        },
      );
      if (!response.ok)
        throw Error(`Не удалось экспортировать подборку (${response.status})`);
      const url = URL.createObjectURL(await response.blob());
      const link = document.createElement("a");
      link.href = url;
      link.download =
        target === "lazer" ? "skill-lab-collection.zip" : "collection.db";
      document.body.append(link);
      link.click();
      link.remove();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
    } catch (error) {
      toast(error.message);
    } finally {
      working = false;
      render();
    }
  }
  $("basket-lazer").onclick = () => download("lazer");
  $("basket-stable").onclick = () => download("stable");
  render();
  return { render };
}
