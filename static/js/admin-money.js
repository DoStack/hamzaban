function groupMoney(value) {
  const text = String(value ?? "").replace(/,/g, "");
  const match = text.match(/^(\d*)(\.?\d{0,2})/);
  if (!match || (!match[1] && !match[2])) return "";
  const whole = match[1].replace(/\B(?=(\d{3})+(?!\d))/g, ",");
  return `${whole}${match[2]}`;
}

function bindMoney(input) {
  if (input.dataset.moneyBound) return;
  input.dataset.moneyBound = "1";
  const paint = () => {
    const next = groupMoney(input.value);
    if (next === input.value) return;
    const fromEnd = input.value.length - (input.selectionStart ?? input.value.length);
    input.value = next;
    const pos = Math.max(next.length - fromEnd, 0);
    input.setSelectionRange(pos, pos);
  };
  input.addEventListener("input", paint);
  paint();
}

document.querySelectorAll("input.money-input").forEach(bindMoney);
