(function () {
  function box(id) {
    var field = document.getElementById(id);
    return field ? field.closest(".form-field") : null;
  }

  function sync() {
    var status = document.getElementById("id_status");
    if (!status) return;
    var reason = box("id_rejection_reason") || box("id_rejection_code");
    var reference = box("id_payment_reference");
    if (reason) reason.hidden = status.value !== "REJECTED";
    if (reference) reference.hidden = status.value !== "PAID";
  }

  document.addEventListener("change", function (event) {
    if (event.target && event.target.id === "id_status") sync();
  });
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", sync);
  else sync();
})();
