import {api, request, t} from "./api-client.js";

const $ = id => document.getElementById(id);

export function setupAccounts(showPage) {
  let auth = null;
  let control = null;
  let lastUser = 0;
  let busy = false;

  function message(value) {
    $("admin-message").textContent = t(value);
  }

  async function mutate(path, body = {}) {
    return request("/lab/api" + path, {
      method: "POST",
      headers: {"Content-Type": "application/json", "X-Mattern-CSRF": auth.csrf},
      body: JSON.stringify(body),
    });
  }

  async function refreshAccount() {
    try {
      auth = await api("/account");
      const user = auth.user;
      $("login-link").hidden = $("settings-login").hidden = Boolean(user) || !auth.login_available;
      $("profile-button").hidden = $("settings-profile").hidden = $("logout").hidden = !user;
      $("admin-tab").hidden = !user?.admin;
      $("account-status").textContent = user
        ? user.username + (user.owner ? " · " + t("Владелец") : user.admin ? " · " + t("Администратор") : "")
        : t(auth.login_available ? "Войди через osu!, чтобы связать профиль." : "Вход пока не настроен.");
      if (user) {
        $("profile-name").textContent = user.username;
        // Only use the avatar after the authenticated identity has been confirmed.
        const avatar = $("profile-avatar");
        avatar.hidden = true;
        try {
          const url = new URL(user.avatar_url);
          if (url.protocol === "https:") {
            avatar.src = url.href;
            avatar.hidden = false;
          }
        } catch { avatar.removeAttribute("src"); }
        $("settings-profile").href = "https://osu.ppy.sh/users/" + user.osu_id;
      }
      if (!user?.admin && !$("admin-page").hidden) showPage("settings");
    } catch (error) {
      $("account-status").textContent = t("Не удалось загрузить аккаунт.");
      $("admin-tab").hidden = true;
    }
  }

  function renderControl(next) {
    control = next;
    $("processing-status").textContent = t(next.paused ? "Приостановлена" : "Разрешена");
    $("processing-toggle").textContent = t(next.paused ? "Возобновить" : "Приостановить");
    $("processing-toggle").disabled = false;
    $("archive-active").textContent = t("Текущий архив") + " · " + next.active_archive;
    $("archive-latest").textContent = t("Найденный архив") + " · " + (next.latest_archive || "—");
    if (next.scan_at) $("archive-latest").append(" · " + new Date(next.scan_at).toLocaleString(document.documentElement.lang));
    const status = next.scan_issue || next.sync_issue;
    $("archive-issue").textContent = status
      ? (status === "scanning" ? t("Ищем архив…") : t("Состояние источника") + " · " + status)
      : next.latest_archive && next.latest_archive !== next.active_archive
        ? t("Найден новый архив. Требуется проверка контрольной суммы перед импортом.")
        : "";
    $("archive-retry").hidden = !next.sync_issue;
  }

  function userRow(user) {
    const row = document.createElement("div");
    const name = document.createElement("a");
    name.href = "https://osu.ppy.sh/users/" + user.osu_id;
    name.target = "_blank";
    name.rel = "noopener noreferrer";
    name.textContent = user.username + " · " + user.osu_id;
    row.append(name);
    if (user.owner) {
      const role = document.createElement("span");
      role.textContent = t("Владелец");
      row.append(role);
    } else {
      const action = document.createElement("button");
      action.textContent = t(user.admin ? "Снять права" : "Выдать права");
      action.onclick = () => run(async () => {
        await mutate("/admin/users", {osu_id:user.osu_id, admin:!user.admin});
        await loadUsers();
        await refreshAccount();
      });
      row.append(action);
    }
    return row;
  }

  async function loadUsers(append = false) {
    if (!append) {
      lastUser = 0;
      $("admin-users").replaceChildren();
    }
    const users = await api("/admin/users?after=" + lastUser);
    for (const user of users) {
      $("admin-users").append(userRow(user));
      lastUser = user.osu_id;
    }
    $("more-users").hidden = users.length < 100;
  }

  async function run(action) {
    if (busy) return;
    busy = true;
    message("Выполняется…");
    try {
      await action();
      message("Готово");
    } catch (error) {
      message(error.message);
      if (error.status === 401 || error.status === 403) await refreshAccount();
    } finally {
      busy = false;
    }
  }

  $("admin-tab").onclick = () => {
    if (!auth?.user?.admin) return;
    showPage("admin");
    run(async () => {
      renderControl(await api("/admin/control"));
      await loadUsers();
    });
  };
  $("processing-toggle").onclick = () => run(async () => {
    renderControl(await mutate("/admin/control", {paused:!control.paused}));
  });
  $("archive-scan").onclick = () => run(async () => {
    renderControl(await mutate("/admin/archive/scan"));
  });
  $("archive-retry").onclick = () => run(async () => {
    renderControl(await mutate("/admin/archive/retry"));
  });
  $("grant-admin").onsubmit = event => {
    event.preventDefault();
    run(async () => {
      await mutate("/admin/users", {osu_id:Number($("grant-id").value), admin:true});
      $("grant-id").value = "";
      await loadUsers();
    });
  };
  $("more-users").onclick = () => run(() => loadUsers(true));
  $("logout").onclick = async () => {
    try {
      await mutate("/account/logout");
      showPage("settings");
      await refreshAccount();
    } catch (error) {
      $("account-status").textContent = error.message;
    }
  };
  const url = new URL(location.href);
  const login = url.searchParams.get("login");
  if (login) {
    url.searchParams.delete("login");
    history.replaceState(null, "", url);
    showPage("settings");
  }
  refreshAccount().then(() => {
    if (login && login !== "ok") {
      $("account-status").textContent = t(login==="cancelled" ? "Вход отменён." : "Не удалось войти через osu!. Проверь настройки OAuth.");
    }
  });
  setInterval(async () => {
    if (!document.hidden && !$("admin-page").hidden && !busy) {
      try {renderControl(await api("/admin/control"));}
      catch {await refreshAccount();}
    }
  }, 10000);
}
