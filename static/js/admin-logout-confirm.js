document.addEventListener("submit", (event) => {
  const form = event.target;
  if (!form.matches("#logout-form")) return;
  if (form.dataset.confirmed === "yes") return;
  event.preventDefault();
  openAdminConfirm(form, "از پنل مدیریت خارج می‌شوید؟");
});

function openAdminConfirm(form, message) {
  if (document.querySelector(".confirm-dialog")) return;

  const dialog = document.createElement("dialog");
  dialog.className = "confirm-dialog";
  const sheet = document.createElement("div");
  sheet.className = "confirm-dialog__sheet";
  const title = document.createElement("h2");
  title.textContent = message;
  const actions = document.createElement("div");
  actions.className = "confirm-dialog__actions";
  const cancel = document.createElement("button");
  cancel.type = "button";
  cancel.className = "secondary-button";
  cancel.textContent = "انصراف";
  const confirm = document.createElement("button");
  confirm.type = "button";
  confirm.className = "danger-button";
  confirm.textContent = "خروج";

  actions.append(cancel, confirm);
  sheet.append(title, actions);
  dialog.append(sheet);
  document.body.append(dialog);

  function close() {
    dialog.close();
    dialog.remove();
  }

  cancel.addEventListener("click", close);
  confirm.addEventListener("click", () => {
    form.dataset.confirmed = "yes";
    close();
    if (typeof form.requestSubmit === "function") form.requestSubmit();
    else form.submit();
  });
  dialog.addEventListener("click", (event) => {
    if (event.target === dialog) close();
  });
  dialog.addEventListener("cancel", (event) => {
    event.preventDefault();
    close();
  });
  dialog.showModal();
}
