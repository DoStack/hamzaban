import { createContext, useContext, useEffect, useRef, useState } from "react";
import { createRoot } from "react-dom/client";

import { api, csrfToken } from "./api.js";

function go(href) {
  const url = new URL(href, window.location.origin);
  window.history.pushState({}, "", url.pathname + url.search + url.hash);
  window.dispatchEvent(new PopStateEvent("popstate"));
  window.scrollTo(0, 0);
}

function appShell(pathname) {
  const path = pathname.endsWith("/") ? pathname : `${pathname}/`;
  if (path.startsWith("/profile/")) return "client";
  if (path.startsWith("/therapists/")) return "site";
  if (path === "/therapist/" || path === "/therapist/register/") return "site";
  if (path.startsWith("/therapist/")) return "therapist";
  return "site";
}

function usePath() {
  const [path, setPath] = useState(() => window.location.pathname + window.location.search);
  useEffect(() => {
    const sync = () => setPath(window.location.pathname + window.location.search);
    const onClick = (event) => {
      const link = event.target.closest("a");
      if (!link || link.target || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
      const url = new URL(link.href, window.location.origin);
      if (url.origin !== window.location.origin) return;
      if (link.hasAttribute("data-reload")) return;
      const here = document.getElementById("app")?.dataset.app || "site";
      if (appShell(url.pathname) !== here) return;
      if (/^\/(admin|api|receipts|licenses|static|ref|sw\.js|manifest\.webmanifest)/.test(url.pathname)) return;
      if (url.pathname.startsWith("/therapist/calendar/")) return;
      event.preventDefault();
      go(url.pathname + url.search + url.hash);
    };
    window.addEventListener("popstate", sync);
    document.addEventListener("click", onClick);
    return () => {
      window.removeEventListener("popstate", sync);
      document.removeEventListener("click", onClick);
    };
  }, []);
  return path;
}

function useFetch(path) {
  const [tick, setTick] = useState(0);
  const [state, setState] = useState({ loading: true, error: "", data: null });
  useEffect(() => {
    let live = true;
    setState((current) => ({ ...current, loading: true, error: "" }));
    api(path)
      .then((data) => {
        if (live) setState({ loading: false, error: "", data });
      })
      .catch((error) => {
        if (live) setState({ loading: false, error: error.message, data: null });
      });
    return () => {
      live = false;
    };
  }, [path, tick]);
  return { ...state, reload: () => setTick((value) => value + 1) };
}

function Icon({ name }) {
  return <span className="material-symbols-outlined" aria-hidden="true">{name}</span>;
}

function Alert({ children }) {
  if (!children) return null;
  return <p className="form-error" role="alert">{children}</p>;
}

function Bone({ className = "" }) {
  return <span className={`bone ${className}`} />;
}

function CardSkeleton({ lines = 2 }) {
  return (
    <article className="record-card skeleton" aria-hidden="true">
      <div className="record-card__row">
        <Bone className="bone--title" />
        <Bone className="bone--chip" />
      </div>
      {Array.from({ length: lines }, (_, index) => <Bone className={index === lines - 1 ? "bone--line bone--short" : "bone--line"} key={index} />)}
    </article>
  );
}

function ListSkeleton({ count = 3, lines = 2 }) {
  return (
    <div className="panel-grid" role="status" aria-label="در حال بارگذاری">
      {Array.from({ length: count }, (_, index) => <CardSkeleton lines={lines} key={index} />)}
    </div>
  );
}

function DirectorySkeleton() {
  return (
    <div className="therapist-grid" role="status" aria-label="در حال بارگذاری">
      {Array.from({ length: 4 }, (_, index) => (
        <article className="therapist-card skeleton" key={index} aria-hidden="true">
          <Bone className="bone--avatar" />
          <div>
            <Bone className="bone--title" />
            <Bone className="bone--line" />
            <Bone className="bone--line bone--short" />
          </div>
          <Bone className="bone--button" />
        </article>
      ))}
    </div>
  );
}

function DetailSkeleton() {
  const boxes = [5, 1, 2, 2, 3, 3];
  return (
    <div className="therapist-layout" role="status" aria-label="در حال بارگذاری">
      <div className="therapist-detail">
        {boxes.map((lines, index) => (
          <section className="profile-box skeleton" key={index} aria-hidden="true">
            <Bone className="bone--title" />
            {index === 0 ? (
              <div className="therapist-detail__header">
                <Bone className="bone--avatar bone--avatar-lg" />
                <div>
                  <Bone className="bone--title" />
                  <Bone className="bone--line bone--short" />
                </div>
              </div>
            ) : null}
            {Array.from({ length: lines }, (_, line) => <Bone className="bone--line" key={line} />)}
          </section>
        ))}
      </div>
      <aside className="reserve-card skeleton" aria-hidden="true">
        <Bone className="bone--title" />
        <Bone className="bone--line" />
        <Bone className="bone--line" />
        <Bone className="bone--line bone--short" />
        <Bone className="bone--button" />
        <Bone className="bone--button" />
      </aside>
    </div>
  );
}

function WalletSkeleton() {
  return (
    <div role="status" aria-label="در حال بارگذاری">
      <section className="wallet-hero skeleton" aria-hidden="true">
        <div className="wallet-hero__top">
          <Bone className="bone--eye" />
          <Bone className="bone--details" />
        </div>
        <Bone className="bone--balance" />
        <div className="wallet-hero__actions">
          <Bone className="bone--button" />
          <Bone className="bone--square" />
        </div>
      </section>
      <Bone className="bone--title wallet-skeleton__title" />
      <div className="panel-grid">
        {Array.from({ length: 3 }, (_, index) => (
          <article className="record-card skeleton wallet-row" key={index} aria-hidden="true">
            <div className="record-card__row">
              <Bone className="bone--line bone--short" />
              <Bone className="bone--chip" />
            </div>
            <Bone className="bone--line" />
          </article>
        ))}
      </div>
    </div>
  );
}

function StatSkeleton() {
  return (
    <dl className="stat-row" role="status" aria-label="در حال بارگذاری">
      {Array.from({ length: 4 }, (_, index) => (
        <div key={index} aria-hidden="true">
          <Bone className="bone--line bone--short" />
          <Bone className="bone--stat" />
        </div>
      ))}
    </dl>
  );
}

function FormSkeleton({ rows = 4 }) {
  return (
    <div className="stack-form" role="status" aria-label="در حال بارگذاری">
      {Array.from({ length: rows }, (_, index) => (
        <span className="skeleton-field" key={index}>
          <Bone className="bone--label" />
          <Bone className="bone--field" />
        </span>
      ))}
    </div>
  );
}

function FaqSkeleton() {
  return (
    <div role="status" aria-label="در حال بارگذاری">
      {Array.from({ length: 4 }, (_, index) => (
        <div className="faq-item skeleton" key={index} aria-hidden="true"><Bone className="bone--faq" /></div>
      ))}
    </div>
  );
}

function CalendarSkeleton() {
  return (
    <div role="status" aria-label="در حال بارگذاری">
      <div className="calendar-head">
        <Bone className="bone--button" />
        <Bone className="bone--title" />
        <Bone className="bone--button" />
      </div>
      <div className="calendar">
        {Array.from({ length: 7 }, (_, index) => <Bone className="bone--line" key={`name-${index}`} />)}
        {Array.from({ length: 35 }, (_, index) => (
          <div className="calendar__day" key={index} aria-hidden="true"><Bone className="bone--line bone--short" /></div>
        ))}
      </div>
    </div>
  );
}

function HoursSkeleton() {
  return (
    <div className="hour-grid" role="status" aria-label="در حال بارگذاری">
      <span />
      {Array.from({ length: 7 }, (_, index) => <Bone className="bone--line" key={`day-${index}`} />)}
      {Array.from({ length: 27 }, (_, row) => (
        <span key={row} style={{ display: "contents" }}>
          <Bone className="bone--line" />
          {Array.from({ length: 7 }, (_, column) => <Bone className="bone--cell" key={column} />)}
        </span>
      ))}
    </div>
  );
}

function toast(message, kind = "ok", persist = false) {
  if (!message) return;
  if (persist) {
    sessionStorage.setItem("avina-toast", JSON.stringify({ message, kind }));
    return;
  }
  window.dispatchEvent(new CustomEvent("avina-toast", { detail: { id: `${Date.now()}-${Math.random()}`, message, kind } }));
}

function ToastStack() {
  const [items, setItems] = useState([]);
  useEffect(() => {
    const show = (item) => {
      setItems((list) => [...list, item]);
      window.setTimeout(() => setItems((list) => list.filter((entry) => entry.id !== item.id)), 4200);
    };
    const onToast = (event) => show(event.detail);
    window.addEventListener("avina-toast", onToast);
    const saved = sessionStorage.getItem("avina-toast");
    if (saved) {
      sessionStorage.removeItem("avina-toast");
      try {
        const item = JSON.parse(saved);
        show({ id: "saved", ...item });
      } catch (_) {}
    }
    return () => window.removeEventListener("avina-toast", onToast);
  }, []);
  if (!items.length) return null;
  return (
    <div className="toast-stack">
      {items.map((item) => (
        <p key={item.id} className={item.kind === "error" ? "toast toast--error" : "toast"} role={item.kind === "error" ? "alert" : "status"}>{item.message}</p>
      ))}
    </div>
  );
}

function ThemeButton() {
  return (
    <button className="theme-toggle" type="button" data-theme-toggle aria-label="تغییر پوسته">
      <span className="material-symbols-outlined theme-toggle__moon" aria-hidden="true">dark_mode</span>
      <span className="material-symbols-outlined theme-toggle__sun" aria-hidden="true">light_mode</span>
    </button>
  );
}

function Logout({ compact = false }) {
  return (
    <form className={compact ? "logout-form logout-form--compact" : "logout-form"} data-logout method="post" action="/accounts/logout/">
      <input type="hidden" name="csrfmiddlewaretoken" value={csrfToken()} />
      <button className={compact ? "section-links__button" : "profile-menu__item logout-form__button"} type="submit">
        {compact ? null : <Icon name="logout" />}
        خروج
      </button>
    </form>
  );
}

function Badge({ status, children }) {
  return <span className={`badge badge--${status}`}>{children}</span>;
}

const HAMYAR_ACTIVE = ["QUEUED", "JOINING", "WAITING", "RECORDING"];

// Hamyar statuses on the shared badge classes: in progress orange (own shade each),
// recording green, finished blue, cancelled gray, failed red.
const HAMYAR_BADGE = {
  QUEUED: "pending",
  JOINING: "submitted",
  WAITING: "awaiting",
  RECORDING: "confirmed",
  COMPLETED: "completed",
  CANCELLED: "cancelled",
  REMOVED: "failed",
  DENIED: "failed",
  BLOCKED: "failed",
  FAILED: "failed",
};

const RECORD_BADGE = {
  PENDING: "pending",
  PROCESSING: "processing",
  READY: "completed",
  FAILED: "failed",
};

function ConfirmDialog({ title, confirmLabel, busy = false, onConfirm, onClose, children }) {
  const dialog = useRef(null);
  useEffect(() => {
    const node = dialog.current;
    node?.showModal();
    return () => node?.close();
  }, []);
  function close() {
    if (!busy) onClose();
  }
  return (
    <dialog
      className="confirm-dialog"
      ref={dialog}
      onCancel={(event) => { event.preventDefault(); close(); }}
      onClick={(event) => { if (event.target === dialog.current) close(); }}
    >
      <div className="confirm-dialog__sheet">
        <h2>{title}</h2>
        {children}
        <div className="confirm-dialog__actions">
          <button className="secondary-button" type="button" disabled={busy} onClick={close}>انصراف</button>
          <button className="danger-button" type="button" disabled={busy} onClick={onConfirm}>{confirmLabel}</button>
        </div>
      </div>
    </dialog>
  );
}

function consentText(value) {
  return value ? "دارد" : "ندارد";
}

function RecordingBlock({ booking, onChange }) {
  const rec = booking.recording;
  const [busy, setBusy] = useState("");
  const [open, setOpen] = useState(false);
  const [detail, setDetail] = useState(null);
  const [detailLoading, setDetailLoading] = useState(false);
  const changeRef = useRef(onChange);
  changeRef.current = onChange;
  const bot = rec?.bot;
  const active = Boolean(bot && HAMYAR_ACTIVE.includes(bot.status)) || Boolean(rec?.can_remove);
  useEffect(() => {
    if (!active) return undefined;
    const timer = window.setInterval(() => changeRef.current?.(), 10000);
    return () => window.clearInterval(timer);
  }, [active]);
  const record = rec?.visible ? rec.record : null;
  const recordId = record?.id;
  useEffect(() => {
    setDetail(null);
    setOpen(false);
  }, [recordId]);
  if (!rec?.available) return null;
  async function call(kind, path, body, fallback) {
    setBusy(kind);
    try {
      const result = await api(path, { method: "POST", body: body || {} });
      if (result.message) toast(result.message);
      changeRef.current?.();
    } catch (err) {
      toast(err.data?.message || fallback, "error");
    } finally {
      setBusy("");
    }
  }
  async function toggleDetail() {
    if (open) {
      setOpen(false);
      return;
    }
    setOpen(true);
    if (detail || !recordId) return;
    setDetailLoading(true);
    try {
      const result = await api(record.url || `/api/meetbot/records/${recordId}/`);
      setDetail(result.record);
    } catch (err) {
      setOpen(false);
      toast(err.data?.message || "متن و صدای جلسه بارگیری نشد.", "error");
    } finally {
      setDetailLoading(false);
    }
  }
  const preparing = record && (record.status === "PENDING" || record.status === "PROCESSING");
  const transcript = detail?.transcript || detail?.captions || "";
  const segments = (detail?.segments || []).filter((item) => item.audio_url);
  return (
    <section className="hamyar-block" aria-label="ضبط با همیار">
      <div className="record-card__row">
        <strong className="hamyar-block__title"><Icon name="mic" />همیار</strong>
        {bot ? <Badge status={HAMYAR_BADGE[bot.status] || "pending"}>{bot.status_label}</Badge> : null}
      </div>
      <label className="hamyar-switch">
        <input
          type="checkbox"
          role="switch"
          checked={Boolean(rec.my_consent)}
          disabled={busy === "consent"}
          onChange={(event) => call("consent", `/api/meetbot/bookings/${booking.id}/consent/`, { consent: event.target.checked }, "رضایت ضبط ذخیره نشد.")}
        />
        <span>ضبط با همیار را می‌پذیرم</span>
      </label>
      <p className="muted hamyar-consents">رضایت مراجع: {consentText(rec.client_consent)} · رضایت درمانگر: {consentText(rec.therapist_consent)}</p>
      {rec.can_invite || rec.can_remove ? (
        <div className="button-row">
          {rec.can_invite ? <button className="secondary-button" type="button" disabled={Boolean(busy)} onClick={() => call("start", `/api/meetbot/bookings/${booking.id}/start/`, null, "دعوت همیار انجام نشد.")}>{busy === "start" ? "در حال دعوت…" : "دعوت همیار"}</button> : null}
          {rec.can_remove ? <button className="danger-button" type="button" disabled={Boolean(busy)} onClick={() => call("stop", `/api/meetbot/bookings/${booking.id}/stop/`, null, "بیرون کردن همیار انجام نشد.")}>{busy === "stop" ? "در حال بیرون کردن…" : "بیرون کردن همیار"}</button> : null}
        </div>
      ) : null}
      {record ? (
        <div className="hamyar-record">
          <div className="record-card__row">
            <span>متن و خلاصهٔ جلسه</span>
            <Badge status={RECORD_BADGE[record.status] || "pending"}>{record.status_label}</Badge>
          </div>
          {preparing ? <p className="muted">در حال آماده‌سازی متن و خلاصه…</p> : null}
          {record.summary ? <p className="hamyar-text">{record.summary}</p> : null}
          {record.status === "READY" ? (
            <button className="secondary-button" type="button" aria-expanded={open} onClick={toggleDetail}>{open ? "بستن متن کامل و صدا" : "نمایش متن کامل و صدا"}</button>
          ) : null}
          {open && detailLoading ? <CardSkeleton lines={3} /> : null}
          {open && detail ? (
            <>
              {transcript ? <div className="hamyar-transcript" tabIndex={0}>{transcript}</div> : <p className="muted">متن جلسه در دسترس نیست.</p>}
              {segments.map((item) => <audio key={item.id} controls preload="none" src={item.audio_url} />)}
            </>
          ) : null}
        </div>
      ) : null}
    </section>
  );
}

function EndCare({ body, onDone, label = "پایان همکاری" }) {
  const [asking, setAsking] = useState(false);
  const [busy, setBusy] = useState(false);
  async function confirm() {
    setBusy(true);
    try {
      const result = await api("/api/meetbot/care/end/", { method: "POST", body });
      toast(result.message || "همکاری پایان یافت.");
      setAsking(false);
      onDone?.();
    } catch (err) {
      toast(err.data?.message || "پایان همکاری انجام نشد.", "error");
    } finally {
      setBusy(false);
    }
  }
  return (
    <>
      <button className="danger-button" type="button" onClick={() => setAsking(true)}>{label}</button>
      {asking ? (
        <ConfirmDialog
          title="پایان همکاری؟"
          confirmLabel={busy ? "در حال ثبت…" : "بله، پایان همکاری"}
          busy={busy}
          onConfirm={confirm}
          onClose={() => setAsking(false)}
        >
          <p>دسترسی درمانگر به ضبط‌ها، متن و خلاصهٔ جلسه‌ها بسته می‌شود.</p>
        </ConfirmDialog>
      ) : null}
    </>
  );
}

const MeContext = createContext({ loading: true, error: "", data: null });

function MeProvider({ children }) {
  const state = useFetch("/api/me/");
  return <MeContext.Provider value={state}>{children}</MeContext.Provider>;
}

function useMe() {
  return useContext(MeContext);
}

function groupMoney(raw) {
  const text = String(raw ?? "").replace(/,/g, "");
  const match = text.match(/^(\d*)(\.?\d{0,2})/);
  if (!match || (!match[1] && !match[2])) return "";
  const whole = match[1].replace(/\B(?=(\d{3})+(?!\d))/g, ",");
  return `${whole}${match[2]}`;
}

function commaNumber(value, digits = 0) {
  const number = Number(value);
  if (!Number.isFinite(number)) return "—";
  return new Intl.NumberFormat("en-US", { minimumFractionDigits: digits, maximumFractionDigits: digits }).format(number);
}

function MoneyFigure({ unit, sign = "", amount, hidden = false, children }) {
  if (hidden) {
    return (
      <span className="money" dir="ltr">
        {unit == null ? null : <span className="money-unit">{unit}</span>}
        <span className="money-amount" dir="ltr">••••</span>
      </span>
    );
  }
  if (unit == null) return <span className="money" dir="ltr">{children}</span>;
  return (
    <span className="money" dir="ltr">
      <span className="money-unit">{unit}</span>
      <span className="money-amount" dir="ltr">{sign}{amount}</span>
    </span>
  );
}

function walletMoney(amount, currency, effect, hidden = false) {
  const text = commaNumber(amount, currency === "IRR" ? 0 : 2);
  const unit = currency === "USD" ? "دلار" : currency === "EUR" ? "یورو" : "تومان";
  const sign = effect === "out" ? "-" : effect === "in" ? "+" : "";
  return <MoneyFigure unit={unit} sign={sign} amount={text} hidden={hidden} />;
}

function displayMoney(raw) {
  return groupMoney(raw).replace(/\.00$/, "").replace(/(\.\d)0$/, "$1");
}

function MoneyInput({ id, name, defaultValue = "", required = false, value, onValue }) {
  const [inner, setInner] = useState(() => displayMoney(defaultValue));
  const shown = value === undefined ? inner : value;
  function update(next) {
    const text = displayMoney(next);
    if (value === undefined) setInner(text);
    if (onValue) onValue(text);
  }
  return <input id={id} name={name} className="ltr" inputMode="decimal" required={required} value={shown} onChange={(event) => update(event.target.value)} />;
}

function stripMoney(body) {
  ["amount", "session_price"].forEach((key) => {
    if (body.has(key)) body.set(key, String(body.get(key)).replace(/,/g, ""));
  });
  return body;
}

function WalletModal({ title, onClose, children, className = "" }) {
  const dialog = useRef(null);
  useEffect(() => {
    const node = dialog.current;
    node?.showModal();
    return () => node?.close();
  }, []);
  return (
    <dialog className={`reserve-dialog ${className}`.trim()} ref={dialog} onClose={onClose} onClick={(event) => { if (event.target === dialog.current) onClose(); }}>
      <div className="reserve-dialog__sheet">
        <div className="record-card__row">
          <h2>{title}</h2>
          <button className="reserve-close" type="button" onClick={onClose} aria-label="بستن"><Icon name="close" /></button>
        </div>
        {children}
      </div>
    </dialog>
  );
}

function walletBankHref(role) {
  return role === "therapist" ? "/therapist/bank/" : "/profile/bank/";
}

function WalletPage({ role }) {
  const Shell = role === "therapist" ? TherapistShell : ClientShell;
  const query = `?role=${role}&currency=IRR`;
  const wallet = useFetch(`/api/wallet/${query}`);
  const accounts = useFetch(`/api/wallet/bank-accounts/?role=${role}`);
  const [modal, setModal] = useState("");
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");
  const [hidden, setHidden] = useState(false);
  const data = wallet.data;
  const saved = (accounts.data?.accounts || []).filter((row) => row.is_active && row.status !== "REJECTED");
  const badge = {
    PENDING: "pending",
    APPROVED: "approved",
    PAID: "paid",
    POSTED: "posted",
    REJECTED: "rejected",
    FAILED: "failed",
    CANCELLED: "cancelled",
    PROCESSING: "processing",
  };
  function closeModal() {
    setModal("");
    setError("");
  }
  async function deposit(event) {
    event.preventDefault();
    const body = stripMoney(new FormData(event.currentTarget));
    body.set("role", role);
    body.set("currency", "IRR");
    try {
      await api("/api/wallet/deposits/", { method: "POST", body });
      setMessage("درخواست واریز ثبت شد.");
      setError("");
      setModal("");
      wallet.reload();
    } catch (err) {
      setError(err.message);
    }
  }
  async function withdraw(event) {
    event.preventDefault();
    const body = stripMoney(new FormData(event.currentTarget));
    body.set("role", role);
    body.set("currency", "IRR");
    try {
      await api("/api/wallet/withdrawals/", { method: "POST", body });
      setMessage("درخواست برداشت ثبت شد.");
      setError("");
      setModal("");
      wallet.reload();
      accounts.reload();
    } catch (err) {
      setError(err.message);
    }
  }
  return (
    <Shell section="wallet">
      <header className="section-heading"><div><p className="eyebrow">موجودی واقعی</p><h1>کیف پول</h1></div></header>
      <Alert>{wallet.error}</Alert>
      {message ? <p className="stat-note">{message}</p> : null}
      {wallet.loading && !data ? <WalletSkeleton /> : null}
      {data ? (
        <>
          <section className="wallet-hero">
            <div className="wallet-hero__top">
              <button className="wallet-eye" type="button" aria-pressed={hidden} aria-label={hidden ? "نمایش مبالغ" : "پنهان کردن مبالغ"} onClick={() => setHidden((value) => !value)}>
                <Icon name={hidden ? "visibility_off" : "visibility"} />
                موجودی
              </button>
              <button className="wallet-details" type="button" onClick={() => setModal("details")}>
                جزئیات
                <Icon name="chevron_left" />
              </button>
            </div>
            <p className="wallet-hero__figure">
              <BalanceMark amount={data.wallet.posted} currency={data.wallet.currency} hidden={hidden} large />
            </p>
            <div className="wallet-hero__actions">
              <button className="wallet-add" type="button" onClick={() => { setError(""); setModal("deposit"); }}>
                <Icon name="add" />
                افزایش موجودی
              </button>
              <button className="wallet-minus" type="button" aria-label="برداشت" onClick={() => { setError(""); setModal("withdraw"); }}>−</button>
            </div>
          </section>
          {(data.balances || []).length > 1 ? (
            <div className="wallet-currencies">
              {data.balances.map((row) => <span key={row.currency}>{walletMoney(row.available, row.currency, "", hidden)}</span>)}
            </div>
          ) : null}
          <h2>تراکنش‌ها</h2>
          {data.transactions?.length ? (
            <div className="affiliate-table-wrap">
              <table className="affiliate-table">
                <thead><tr><th>تاریخ</th><th>نوع</th><th>مبلغ</th><th>وضعیت</th><th>شماره</th></tr></thead>
                <tbody>
                  {data.transactions.map((row) => (
                    <tr key={row.id}>
                      <td title={row.date_gregorian}>{row.date}</td>
                      <td>{row.type_label}</td>
                      <td className="money-cell">{walletMoney(row.amount, row.currency, row.effect, hidden)}</td>
                      <td><Badge status={badge[row.status] || "pending"}>{row.status_label}</Badge></td>
                      <td className="ltr">{row.reference}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : <p className="empty-state">هنوز تراکنشی در این کیف ثبت نشده است.</p>}
          {role === "therapist" ? <SessionPayments hidden={hidden} /> : null}
        </>
      ) : null}
      {modal === "details" ? (
        <WalletModal title="جزئیات کیف پول" onClose={closeModal}>
          <dl className="wallet-breakdown">
            <div><dt>موجودی</dt><dd><BalanceMark amount={data?.wallet?.posted} currency={data?.wallet?.currency} hidden={hidden} /></dd></div>
            <div><dt>قابل برداشت</dt><dd><BalanceMark amount={data?.wallet?.available} currency={data?.wallet?.currency} hidden={hidden} /></dd></div>
            <div><dt>در حال بررسی</dt><dd><BalanceMark amount={data?.wallet?.pending || "0"} currency={data?.wallet?.currency} hidden={hidden} quiet /></dd></div>
            <div><dt>غیرقابل برداشت</dt><dd><BalanceMark amount={data?.wallet?.reserved} currency={data?.wallet?.currency} hidden={hidden} quiet /></dd></div>
          </dl>
          <p className="wallet-note"><Icon name="info" /> مبلغ غیرقابل برداشت در کیف شماست و تا پایان درخواست برداشت نمی‌توانید آن را دوباره بردارید.</p>
        </WalletModal>
      ) : null}
      {modal === "deposit" ? (
        <WalletModal title="واریز" onClose={closeModal}>
          <form className="stack" onSubmit={deposit}>
            {data?.bank_details ? <p>واریز به {data.bank_details.bank_name} · <span className="ltr">{data.bank_details.iban}</span></p> : null}
            <label>مبلغ (تومان)<MoneyInput name="amount" required /></label>
            <label>رسید پرداخت<input name="receipt" type="file" accept="image/*,.pdf" required /></label>
            <Alert>{error}</Alert>
            <button className="primary-button" type="submit">ثبت درخواست واریز</button>
          </form>
        </WalletModal>
      ) : null}
      {modal === "withdraw" ? (
        <WalletModal title="برداشت" onClose={closeModal}>
          {saved.length ? (
            <form className="stack" onSubmit={withdraw}>
              <WithdrawAmount available={data?.wallet?.available} />
              <label>حساب مقصد
                <select name="bank_account" required defaultValue={saved.find((row) => row.is_default)?.id || saved[0].id}>
                  {saved.map((row) => <option key={row.id} value={row.id}>{row.bank_name} · {row.iban}</option>)}
                </select>
              </label>
              <Alert>{error}</Alert>
              <button className="primary-button" type="submit">ثبت درخواست برداشت</button>
            </form>
          ) : (
            <p>برای برداشت، اول یک <a href={walletBankHref(role)}>حساب بانکی</a> ذخیره کنید.</p>
          )}
        </WalletModal>
      ) : null}
    </Shell>
  );
}

function BalanceMark({ amount, currency = "IRR", hidden = false, large = false, quiet = false }) {
  const number = Number(amount);
  const digits = Number.isFinite(number) ? commaNumber(number, currency === "IRR" ? 0 : 2) : "—";
  const unit = currency === "USD" ? "دلار" : currency === "EUR" ? "یورو" : "تومان";
  const calm = quiet || number === 0;
  return (
    <span className={calm ? "balance-mark is-quiet" : "balance-mark"}>
      <span className={large ? "balance-mark__amount is-large" : "balance-mark__amount"}>{hidden ? "••••" : digits}</span>
      <span className="balance-mark__unit">{unit}</span>
    </span>
  );
}

function WithdrawAmount({ available }) {
  const [amount, setAmount] = useState("");
  const remaining = displayMoney(available);
  const canFill = Number(String(available ?? "").replace(/,/g, "")) > 0;
  return (
    <>
      <label htmlFor="withdraw-amount">مبلغ (تومان)</label>
      <div className="amount-row">
        <MoneyInput id="withdraw-amount" name="amount" required value={amount} onValue={setAmount} />
        <button className="secondary-button" type="button" disabled={!canFill} onClick={() => setAmount(remaining)}>همه مانده</button>
      </div>
    </>
  );
}

function BankAccounts({ role }) {
  const accounts = useFetch(`/api/wallet/bank-accounts/?role=${role}`);
  const [modal, setModal] = useState("");
  const [pending, setPending] = useState(null);
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");
  function closeModal() {
    setModal("");
    setPending(null);
    setError("");
  }
  async function saveAccount(event) {
    event.preventDefault();
    const body = new FormData(event.currentTarget);
    body.set("role", role);
    try {
      await api("/api/wallet/bank-accounts/", { method: "POST", body });
      setMessage("حساب بانکی ذخیره شد.");
      setError("");
      setModal("");
      accounts.reload();
    } catch (err) {
      setError(err.message);
    }
  }
  async function removeAccount() {
    const body = new FormData();
    body.set("role", role);
    body.set("action", "delete");
    body.set("id", String(pending.id));
    try {
      await api("/api/wallet/bank-accounts/", { method: "POST", body });
      setMessage("حساب بانکی حذف شد.");
      closeModal();
      accounts.reload();
    } catch (err) {
      setError(err.message);
    }
  }
  const rows = accounts.data?.accounts || [];
  const banks = accounts.data?.banks || [];
  return (
    <>
      <div className="record-card__row">
        <h2>حساب‌های بانکی</h2>
        <button className="wallet-accounts__add" type="button" aria-label="افزودن حساب بانکی" onClick={() => { setError(""); setModal("add"); }}>
          <Icon name="add" />
        </button>
      </div>
      <Alert>{accounts.error}</Alert>
      {message ? <p className="stat-note">{message}</p> : null}
      {accounts.loading ? <p className="muted">در حال خواندن حساب‌ها…</p> : null}
      {rows.length ? (
        <ul className="wallet-accounts">
          {rows.map((row) => (
            <li key={row.id}>
              <div className="record-card__row">
                <strong>{row.bank_name}</strong>
                <span className="wallet-accounts__tools">
                  <Badge status={row.status === "VERIFIED" ? "approved" : row.status === "REJECTED" ? "rejected" : "pending"}>{row.status_label}</Badge>
                  <button className="wallet-accounts__remove" type="button" aria-label="حذف حساب" onClick={() => { setError(""); setPending(row); setModal("delete"); }}>
                    <Icon name="delete" />
                  </button>
                </span>
              </div>
              <span>صاحب حساب: {row.holder}</span>
              <span className="ltr">شماره حساب: {row.account_number}</span>
              <span className="ltr">شماره کارت: {row.card_number}</span>
              <span className="ltr">شبا: {row.iban}</span>
            </li>
          ))}
        </ul>
      ) : accounts.loading ? null : <p className="empty-state">هنوز حسابی ذخیره نشده است.</p>}
      {modal === "add" ? (
        <WalletModal title="حساب تازه" onClose={closeModal}>
          <form className="stack" onSubmit={saveAccount}>
            <label>بانک
              <select name="bank" required defaultValue="">
                <option value="" disabled>یک بانک را انتخاب کنید</option>
                {banks.map((bank) => <option key={bank.code} value={bank.code}>{bank.name}</option>)}
              </select>
            </label>
            <label>صاحب حساب<input name="account_holder_name" required /></label>
            <label>شماره حساب<input className="ltr" name="account_number" inputMode="numeric" required /></label>
            <label>شماره کارت<input className="ltr" name="card_number" inputMode="numeric" maxLength="16" required /></label>
            <label>شبا<input className="ltr" name="iban" required /></label>
            <Alert>{error}</Alert>
            <button className="primary-button" type="submit">ذخیره حساب</button>
          </form>
        </WalletModal>
      ) : null}
      {modal === "delete" ? (
        <WalletModal title="حذف حساب" onClose={closeModal}>
          <p>این حساب دیگر در فهرست نشان داده نمی‌شود.</p>
          <Alert>{error}</Alert>
          <button className="danger-button" type="button" onClick={removeAccount}>حذف حساب</button>
        </WalletModal>
      ) : null}
    </>
  );
}

function AccountTabs({ infoHref, bankHref, tab }) {
  return (
    <nav className="account-tabs" aria-label="بخش‌های حساب کاربری">
      <a className={tab === "bank" ? "" : "is-active"} href={infoHref} aria-current={tab === "bank" ? undefined : "page"}>اطلاعات</a>
      <a className={tab === "bank" ? "is-active" : ""} href={bankHref} aria-current={tab === "bank" ? "page" : undefined}>حساب بانکی</a>
    </nav>
  );
}

function ClientShell({ section, children }) {
  const { loading, data } = useMe();
  const me = data || {};
  const waiting = loading && !data;
  const items = [
    ["account", "/profile/account/", "manage_accounts", "حساب کاربری", "حساب"],
    ["overview", "/profile/", "dashboard", "نمای کلی", "خانه"],
    ["sessions", "/profile/sessions/", "event", "جلسه‌های من", "جلسه‌ها"],
    ["wallet", "/profile/wallet/", "account_balance_wallet", "کیف پول", "کیف"],
    ["affiliate", "/profile/affiliate/", "handshake", "همکاری در معرفی", "همکاری"],
    ["notifications", "/profile/notifications/", "notifications", "اعلانات", "اعلان"],
  ];
  return (
    <div className="profile-shell">
      <aside className="profile-sidebar">
        <Identity name={me.name || ""} email={me.email || ""} phone={me.phone || ""} loading={waiting} />
        <nav className="profile-menu" aria-label="بخش‌های حساب">
          {items.map(([key, href, icon, label]) => (
            <a className={section === key ? "profile-menu__item is-active" : "profile-menu__item"} key={key} href={href} aria-current={section === key ? "page" : undefined}>
              <Icon name={icon} /> {label}
            </a>
          ))}
          <a className="profile-menu__item" href="/therapists/"><Icon name="search" /> پیدا کردن درمانگر</a>
          <Logout />
        </nav>
      </aside>
      <section className="profile-main">
        <Identity name={me.name || ""} email={me.email || ""} phone={me.phone || ""} bar loading={waiting} />
        <nav className="section-links" aria-label="میانبرهای حساب">
          <a href="/therapists/">درمانگرها</a>
          <Logout compact />
        </nav>
        {children}
      </section>
      <nav className="mobile-profile-nav" aria-label="ناوبری موبایل">
        {items.map(([key, href, icon, , short]) => (
          <a className={section === key ? "is-active" : ""} key={key} href={href} aria-current={section === key ? "page" : undefined}>
            <Icon name={icon} />{short}
          </a>
        ))}
      </nav>
    </div>
  );
}

function TherapistShell({ section, children }) {
  const { loading, data } = useMe();
  const me = data || {};
  const waiting = loading && !data;
  const items = [
    ["profile", "/therapist/profile/", "manage_accounts", "حساب کاربری"],
    ["today", "/therapist/home/", "dashboard", "امروز"],
    ["sessions", "/therapist/sessions/", "event", "جلسه‌ها"],
    ["students", "/therapist/students/", "group", "دانشجوها"],
    ["caseload", "/therapist/caseload/", "psychology", "حال مراجعان"],
    ["tasks", "/therapist/tasks/", "task_alt", "کارها"],
    ["notifications", "/therapist/notifications/", "notifications", "اعلانات"],
    ["wallet", "/therapist/wallet/", "account_balance_wallet", "کیف پول"],
    ["affiliate", "/therapist/affiliate/", "handshake", "همکاری"],
    ["hours", "/therapist/hours/", "schedule", "ساعت‌ها"],
  ];
  const mobile = items.filter(([key]) => ["today", "sessions", "students", "tasks"].includes(key));
  return (
    <div className="profile-shell">
      <aside className="profile-sidebar">
        <Identity name={me.name || ""} email={me.email || ""} phone={me.phone || ""} photo={me.photo} loading={waiting} />
        <nav className="profile-menu" aria-label="بخش‌های درمانگر">
          {items.map(([key, href, icon, label]) => (
            <a className={section === key ? "profile-menu__item is-active" : "profile-menu__item"} key={key} href={href} aria-current={section === key ? "page" : undefined}>
              <Icon name={icon} /> {label}
            </a>
          ))}
          <Logout />
        </nav>
      </aside>
      <section className="profile-main">
        <Identity name={me.name || ""} email={me.email || ""} phone={me.phone || ""} photo={me.photo} bar loading={waiting} />
        <nav className="section-links" aria-label="میانبرهای درمانگر">
          <a href="/therapist/profile/">حساب کاربری</a>
          <a href="/therapist/notifications/">اعلانات</a>
          <a href="/therapist/caseload/">حال مراجعان</a>
          <a href="/therapist/wallet/">کیف پول</a>
          <a href="/therapist/affiliate/">همکاری</a>
          <a href="/therapist/hours/">ساعت‌ها</a>
          <Logout compact />
        </nav>
        {children}
      </section>
      <nav className="mobile-profile-nav" aria-label="ناوبری موبایل">
        {mobile.map(([key, href, icon, label]) => (
          <a className={section === key ? "is-active" : ""} key={key} href={href} aria-current={section === key ? "page" : undefined}>
            <Icon name={icon} />{label}
          </a>
        ))}
      </nav>
    </div>
  );
}

function Identity({ name, email, phone, photo, bar = false, loading = false }) {
  return (
    <div className={bar ? "profile-identity profile-identity--bar" : "profile-identity"}>
      {photo ? <img className="avatar" src={photo} alt="" /> : <span className="avatar avatar--icon"><Icon name="person" /></span>}
      <div>
        {loading ? <Bone className="bone--title" /> : <strong>{name}</strong>}
        {loading ? <Bone className="bone--line bone--short" /> : <span className="profile-identity__email" dir="ltr" title={email}>{email || "ایمیل ثبت نشده"}</span>}
        {loading || !phone ? null : <span dir="ltr">{phone}</span>}
      </div>
      <ThemeButton />
    </div>
  );
}

function InstallApp({ title, detail, href }) {
  return (
    <section className="landing-section">
      <div className="landing-wrap">
        <div className="install-row">
          <div>
            <h2>{title}</h2>
            <p className="muted">{detail}</p>
          </div>
          <a className="primary-button" href={href} data-reload>نصب برنامه</a>
        </div>
      </div>
    </section>
  );
}

function Home() {
  const { loading, error, data } = useFetch("/api/home/");
  return (
    <>
      <section className="hero">
        <div className="landing-wrap hero__inner">
          <p className="eyebrow">تراپی، از همین‌جا</p>
          <h1>درمانگر مناسب خود را پیدا کنید</h1>
          <p className="hero__lead">آوینا فهرست درمانگرها و زمان‌های آزادشان را نشان می‌دهد تا مسیر جلسه را ساده‌تر ببینید.</p>
          <div className="hero__actions">
            <a className="primary-button" href="/therapists/">دیدن درمانگرها</a>
            <a className="secondary-button" href="/accounts/register/">ساخت حساب</a>
          </div>
        </div>
      </section>
      <section className="landing-section">
        <div className="landing-wrap about-layout">
          <div>
            <p className="eyebrow">آشنایی</p>
            <h2>آوینا چیست؟</h2>
            <p className="muted">آوینا یک وب‌سایت برای مراجع و درمانگر است. مسیر اول تراپی است. مراجع درمانگر تأییدشده را می‌بیند و مبلغ جلسه را با کیف پول می‌پردازد.</p>
          </div>
          <ul className="about-points">
            <li><strong>پیدا کردن درمانگر</strong><span>نام، تخصص یا رویکرد را جستجو کنید.</span></li>
            <li><strong>دیدن زمان آزاد</strong><span>برنامهٔ هر درمانگر در صفحهٔ خودش است.</span></li>
            <li><strong>حساب مراجع</strong><span>فضای شخصی برای ادامهٔ مسیر شماست.</span></li>
          </ul>
        </div>
      </section>
      <InstallApp title="برنامهٔ مراجع" detail="برای نصب، اول وارد صفحهٔ ورود مراجع شوید." href="/accounts/login/?app=client&next=/profile/" />
      <section className="landing-section landing-section--soft">
        <div className="landing-wrap">
          <h2 className="visually-hidden">آمار نمونه</h2>
          <Alert>{error}</Alert>
          {loading && !data ? <StatSkeleton /> : (
            <dl className="stat-row">
              {(data?.stats || []).map((stat) => (
                <div key={stat.label}><dt>{stat.label}</dt><dd>{stat.value}</dd></div>
              ))}
            </dl>
          )}
          <p className="stat-note">این عددها نمونهٔ معرفی هستند، نه آمار زنده.</p>
        </div>
      </section>
      <section className="landing-section" id="faq">
        <div className="landing-wrap faq-layout">
          <div>
            <p className="eyebrow">پرسش‌ها</p>
            <h2>سؤال‌های رایج</h2>
          </div>
          <div className="faq-list">
            {loading && !data ? <FaqSkeleton /> : (data?.faqs || []).map((item) => (
              <details className="faq-item" key={item.question}>
                <summary>{item.question}</summary>
                <p>{item.answer}</p>
              </details>
            ))}
          </div>
        </div>
      </section>
    </>
  );
}

function Crumb({ items }) {
  return (
    <nav className="breadcrumb" aria-label="مسیر">
      <ol>
        {items.map((item) => (
          <li key={item.label}>
            {item.href ? <a href={item.href}>{item.label}</a> : <span aria-current="page">{item.label}</span>}
          </li>
        ))}
      </ol>
    </nav>
  );
}

function TherapistList() {
  const path = usePath();
  const query = new URLSearchParams(path.split("?")[1] || "").get("q") || "";
  const { loading, error, data } = useFetch(`/api/therapists/?q=${encodeURIComponent(query)}`);
  return (
    <section className="landing-section">
      <div className="landing-wrap">
        <Crumb items={[{ label: "خانه", href: "/" }, { label: "درمانگرها" }]} />
        <p className="eyebrow">تأییدشده، با وقت آزاد</p>
        <h1>درمانگرها</h1>
        <form className="search-bar" role="search" onSubmit={(event) => { event.preventDefault(); go(`/therapists/?q=${encodeURIComponent(new FormData(event.currentTarget).get("q") || "")}`); }}>
          <label htmlFor="therapist-query">جستجو</label>
          <div className="search-bar__row">
            <input id="therapist-query" name="q" defaultValue={query} placeholder="نام، تخصص یا رویکرد" autoComplete="off" />
            <button className="primary-button" type="submit">جستجو</button>
          </div>
        </form>
        <Alert>{error}</Alert>
        {loading && !data ? <DirectorySkeleton /> : null}
        {data && data.therapists.length ? (
          <div className="therapist-grid">
            {data.therapists.map((item) => (
              <article className="therapist-card" key={item.slug}>
                {item.photo ? <img className="avatar" src={item.photo} alt="" /> : <span className="avatar" aria-hidden="true">{item.name.slice(0, 1)}</span>}
                <div>
                  <h2>{item.name}</h2>
                  <p>{item.approach} · <MoneyFigure>{item.price}</MoneyFigure></p>
                  <p>{item.specialties.join("، ")}</p>
                  {item.education?.length ? <p>{item.education.join("، ")}</p> : null}
                </div>
                <a className="secondary-button" href={`/therapists/${item.slug}/`}>زمان‌های آزاد</a>
              </article>
            ))}
          </div>
        ) : null}
        {data && !data.therapists.length ? <p className="empty-state">درمانگری با این جستجو پیدا نشد. عبارت دیگری را امتحان کنید.</p> : null}
      </div>
    </section>
  );
}

const WEEK_COUNTS = [2, 4, 6, 8, 10, 12];

function faCount(value) {
  return String(value).replace(/\d/g, (digit) => "۰۱۲۳۴۵۶۷۸۹"[digit]);
}

function meetingSummary(items) {
  if (items.length > 1) return `${items.length} جلسه`;
  return items[0]?.label || "";
}

function weeklySummary(slot, count) {
  return `${slot.name} ها ساعت ${faCount(slot.time)} (${faCount(count)} جلسه).`;
}

function Checkout({ pay, busy, chargeMessage, onPay, onCharge, onGateway }) {
  const due = Number(pay.amount);
  const balance = Number(pay.wallet_available);
  const short = !Number.isFinite(balance) || balance < due;
  return (
    <div className="stack">
      <p>مبلغ جلسه: {walletMoney(pay.amount, pay.currency)}</p>
      <p>موجودی کیف پول: {walletMoney(pay.wallet_available, pay.currency)}</p>
      {pay.wallet_error ? <p className="form-error">{pay.wallet_error}</p> : null}
      <button className="secondary-button" type="button" disabled={!pay.ipg_available || busy} onClick={onGateway}>درگاه پرداخت</button>
      {pay.ipg_available ? null : <p className="muted">درگاه پرداخت هنوز فعال نیست.</p>}
      {short ? (
        <form className="stack" onSubmit={onCharge}>
          <p>موجودی کافی نیست. اول کیف پول را شارژ کنید، بعد از تأیید با کیف پول پرداخت کنید.</p>
          <label>مبلغ شارژ (تومان)<MoneyInput name="amount" required /></label>
          <label>رسید پرداخت<input name="receipt" type="file" accept="image/*,.pdf" required /></label>
          {chargeMessage ? <p className="stat-note">{chargeMessage}</p> : null}
          <button className="primary-button" type="submit" disabled={busy}>{busy ? "در حال ثبت…" : "ثبت شارژ کیف پول"}</button>
        </form>
      ) : (
        <form className="stack" onSubmit={onPay}>
          <label htmlFor="note">توضیح برای درمانگر</label>
          <textarea id="note" name="note" rows="3" maxLength={1000} placeholder="موضوع جلسه یا نکته‌ای که درمانگر باید بداند" />
          <label className="hamyar-switch" htmlFor="recording_consent">
            <input id="recording_consent" name="recording_consent" type="checkbox" value="1" aria-describedby="recording_consent_help" />
            <span>ضبط جلسه با همیار (منشی جلسه) را می‌پذیرم</span>
          </label>
          <p className="field-help" id="recording_consent_help">همیار فقط وقتی ضبط می‌کند که درمانگر هم موافق باشد؛ هر زمان می‌توانید آن را بیرون کنید.</p>
          <button className="primary-button" type="submit" disabled={busy}>{busy ? "در حال پرداخت…" : "پرداخت با کیف پول"}</button>
        </form>
      )}
    </div>
  );
}

function ReserveDialog({ open, onClose, data, slug, initialSlotId = "", mode = "slots" }) {
  const dialog = useRef(null);
  const appliedSlot = useRef("");
  const weeks = data?.weeks || [];
  const [weekIndex, setWeekIndex] = useState(0);
  const [dayKey, setDayKey] = useState("");
  const [step, setStep] = useState("time");
  const [slot, setSlot] = useState(null);
  const [picks, setPicks] = useState([]);
  const [weeklySlot, setWeeklySlot] = useState(null);
  const [weekCount, setWeekCount] = useState(10);
  const [plan, setPlan] = useState(null);
  const [pay, setPay] = useState(null);
  const [payError, setPayError] = useState("");
  const [chargeMessage, setChargeMessage] = useState("");
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    const node = dialog.current;
    if (!node) return;
    if (open && !node.open) node.showModal();
    if (!open && node.open) node.close();
  }, [open]);
  useEffect(() => {
    if (open) return;
    appliedSlot.current = "";
    setStep("time");
    setSlot(null);
    setPicks([]);
    setWeeklySlot(null);
    setWeekCount(10);
    setPlan(null);
    setPay(null);
    setPayError("");
    setChargeMessage("");
    setBusy(false);
  }, [open]);
  useEffect(() => {
    if (!open) return;
    const todayWeek = weeks.findIndex((week) => week.days.some((day) => day.badge === "امروز"));
    const firstWithSlots = weeks.findIndex((week) => week.days.some((day) => day.slots.length));
    const index = todayWeek >= 0 ? todayWeek : Math.max(firstWithSlots, 0);
    setWeekIndex(index);
    const today = weeks[index]?.days.find((day) => day.badge === "امروز" && day.slots.length);
    setDayKey(today ? today.key : "");
  }, [open, weeks]);
  useEffect(() => {
    if (!open || mode === "weekly" || !initialSlotId || !weeks.length || appliedSlot.current === String(initialSlotId)) return;
    appliedSlot.current = String(initialSlotId);
    let found = null;
    let label = "";
    weeks.forEach((week) => week.days.forEach((day) => {
      const match = day.slots.find((item) => String(item.id) === String(initialSlotId));
      if (match) {
        found = match;
        label = `${day.label}، ساعت ${match.time}`;
      }
    }));
    if (!found || data?.is_therapist) {
      setPayError(found ? "" : "این وقت دیگر آزاد نیست.");
      setStep("time");
      return;
    }
    const nextSlot = { id: found.id, time: found.time, label };
    setPicks([nextSlot]);
    setSlot(nextSlot);
    setPay(null);
    setPayError("");
    setStep("pay");
  }, [open, mode, initialSlotId, weeks, data?.is_therapist]);
  useEffect(() => {
    if (step !== "pay" || !data?.can_book || mode === "weekly" || picks.length !== 1) return undefined;
    let live = true;
    setPay(null);
    setPayError("");
    api(`/api/book/${slug}/${picks[0].id}/`)
      .then((result) => { if (live) setPay(result); })
      .catch((error) => { if (live) setPayError(error.message); });
    return () => { live = false; };
  }, [step, picks, slug, data?.can_book, mode]);
  const week = weeks[weekIndex];
  const selected = week?.days.find((day) => day.key === dayKey);
  const chosen = mode === "weekly" ? (plan?.meetings || []).filter((item) => item.available) : picks;
  const summary = mode === "weekly" && weeklySlot ? weeklySummary(weeklySlot, chosen.length) : meetingSummary(chosen);
  function choose(item, day) {
    if (data?.is_therapist) return;
    const nextSlot = { id: item.id, time: item.time, name: day.name, label: `${day.label}، ساعت ${item.time}` };
    if (mode === "weekly") {
      setWeeklySlot(nextSlot);
      setPlan(null);
      setPayError("");
      setStep("count");
      return;
    }
    setPicks((current) => current.some((row) => row.id === item.id) ? current.filter((row) => row.id !== item.id) : [...current, nextSlot]);
  }
  async function loadPlan() {
    if (!weeklySlot) return;
    if (!data?.can_book) {
      dialog.current?.close();
      go(`/accounts/login/?next=${encodeURIComponent(`/therapists/${slug}/`)}`);
      return;
    }
    setBusy(true);
    setPayError("");
    try {
      const result = await api(`/api/book/${slug}/weekly/${weeklySlot.id}/?weeks=${weekCount}`);
      setPlan(result);
      setStep("plan");
    } catch (error) {
      setPayError(error.message);
    } finally {
      setBusy(false);
    }
  }
  function openPayment() {
    if (!data?.can_book) {
      dialog.current?.close();
      go(`/accounts/login/?next=${encodeURIComponent(`/therapists/${slug}/`)}`);
      return;
    }
    if (mode === "weekly" && plan) {
      setPay({ amount: plan.amount, wallet_available: plan.wallet_available, currency: plan.currency || data?.currency || "IRR", notice: plan.notice, ipg_available: Boolean(plan.ipg_available) });
    } else if (picks.length !== 1) {
      const currency = data?.currency || "IRR";
      setPay(null);
      api(`/api/wallet/?role=client&currency=${currency}`)
        .then((row) => setPay({ amount: (Number(data?.session_price) * picks.length).toFixed(2), wallet_available: row.wallet.available, currency, notice: data?.notice, ipg_available: Boolean(row.ipg_available) }))
        .catch((error) => setPayError(error.message));
    }
    setPayError("");
    setChargeMessage("");
    setStep("pay");
  }
  async function sendPayment(method, body) {
    setBusy(true);
    setPayError("");
    try {
      body.set("payment_method", method);
      let result;
      if (mode === "weekly") {
        body.append("weeks", String(weekCount));
        body.append("meetings", String(plan?.available || chosen.length));
        result = await api(`/api/book/${slug}/weekly/${weeklySlot.id}/`, { method: "POST", body });
      } else if (picks.length > 1) {
        picks.forEach((item) => body.append("slots", item.id));
        result = await api(`/api/book/${slug}/many/`, { method: "POST", body });
      } else {
        result = await api(`/api/book/${slug}/${picks[0].id}/`, { method: "POST", body });
      }
      setPay(result);
      setStep("success");
    } catch (error) {
      setPayError(error.message);
    } finally {
      setBusy(false);
    }
  }
  function submit(event) {
    event.preventDefault();
    return sendPayment("wallet", new FormData(event.currentTarget));
  }
  function payByGateway() {
    if (!pay?.ipg_available) return;
    return sendPayment("IPG", new FormData());
  }
  const titles = {
    slots: { time: "انتخاب زمان", pay: "پرداخت", success: "رزرو ثبت شد" },
    weekly: { time: "رزرو هفتگی", count: "چند هفته", plan: "جلسه‌های هفتگی", pay: "پرداخت", success: "رزرو ثبت شد" },
  };
  const title = (titles[mode] || titles.slots)[step] || "رزرو";
  const hint = mode === "weekly"
    ? "ساعتی را انتخاب کنید که هر هفته تکرار شود."
    : (selected ? "یک یا چند ساعت را انتخاب کنید." : `یک روز را انتخاب کنید. وقت‌های امروز هم، اگر حداقل ${data?.notice ?? ""} ساعت دیگر باشند، قابل رزرو هستند.`);
  return (
    <dialog className="reserve-dialog" ref={dialog} onClose={onClose} onClick={(event) => { if (event.target === dialog.current) onClose(); }}>
      <div className="reserve-dialog__sheet">
        {step === "pay" ? null : (
          <div className="record-card__row">
            <h2>{title}</h2>
            <button className="reserve-close" type="button" onClick={onClose} aria-label="بستن"><Icon name="close" /></button>
          </div>
        )}
        {step === "time" ? (
          <>
            {week ? <p className="muted reserve-hint">{hint}</p> : null}
            {week ? (
              <>
                <div className="week-strip">
                  <button className="week-nav" type="button" aria-label="هفته قبل" onClick={() => { setWeekIndex((value) => Math.max(0, value - 1)); setDayKey(""); }} disabled={weekIndex === 0}><Icon name="chevron_right" /></button>
                  <div className="week-days">
                    {week.days.map((day) => (
                      <button className={day.key === dayKey ? "week-day is-selected" : "week-day"} type="button" key={day.key} disabled={!day.slots.length} onClick={() => setDayKey(day.key)}>
                        <span>{day.name}</span>
                        <strong>{day.number}</strong>
                        {day.badge ? <em className="week-day__badge">{day.badge}</em> : <em className="week-day__badge" />}
                      </button>
                    ))}
                  </div>
                  <button className="week-nav" type="button" aria-label="هفته بعد" onClick={() => { setWeekIndex((value) => Math.min(weeks.length - 1, value + 1)); setDayKey(""); }} disabled={weekIndex >= weeks.length - 1}><Icon name="chevron_left" /></button>
                </div>
                {selected ? (
                  <div className="time-list">
                    {selected.slots.map((item) => {
                      const picked = mode !== "weekly" && picks.some((row) => row.id === item.id);
                      return <button className={picked ? "time-chip is-selected" : "time-chip"} type="button" key={item.id} onClick={() => choose(item, selected)}>{item.time}</button>;
                    })}
                  </div>
                ) : null}
                {mode !== "weekly" && picks.length > 1 ? <p className="muted">{picks.length} جلسه انتخاب شده است.</p> : null}
                {mode !== "weekly" ? <button className="primary-button" type="button" disabled={!picks.length} onClick={openPayment}>ادامه</button> : null}
              </>
            ) : <p className="empty-state">فعلاً وقت آزادی نیست.</p>}
            <Alert>{payError}</Alert>
            {data?.is_therapist ? <p className="schedule-note">رزرو از حساب درمانگر انجام نمی‌شود.</p> : null}
          </>
        ) : null}
        {step === "count" && weeklySlot ? (
          <div className="week-count">
            <p className="muted">هر هفته همان ساعت {weeklySlot.time}.</p>
            <p id="week-count-label">تعداد هفته</p>
            <div className="time-list" role="radiogroup" aria-labelledby="week-count-label">
              {WEEK_COUNTS.map((count) => (
                <button className={count === weekCount ? "time-chip is-selected" : "time-chip"} type="button" role="radio" aria-checked={count === weekCount} key={count} onClick={() => setWeekCount(count)}>{faCount(count)}</button>
              ))}
            </div>
            <button className="primary-button" type="button" disabled={busy} onClick={loadPlan}>{busy ? "در حال بررسی…" : "نمایش جلسه‌ها"}</button>
            <Alert>{payError}</Alert>
          </div>
        ) : null}
        {step === "plan" && plan ? (
          <>
            <p className="muted">{plan.available} جلسه از {plan.weeks} هفته آزاد است.</p>
            {plan.meetings.some((item) => !item.available) ? (
              <ul className="series-list">
                {plan.meetings.filter((item) => !item.available).map((item) => (
                  <li className="is-closed" key={item.label}>
                    <span>{item.label}</span>
                    <span>{item.reason}</span>
                  </li>
                ))}
              </ul>
            ) : null}
            {plan.available >= 2 ? <button className="primary-button" type="button" onClick={openPayment}>ادامه و پرداخت</button> : <p className="schedule-note">برای رزرو هفتگی حداقل دو هفته آزاد لازم است.</p>}
          </>
        ) : null}
        {step === "pay" && chosen.length ? (
          <>
            <div className="reserve-person">
              {data?.therapist?.photo ? <img className="avatar" src={data.therapist.photo} alt="" /> : <span className="avatar">{(data?.therapist?.name || "د").slice(0, 1)}</span>}
              <strong>{data?.therapist?.name}</strong>
              <button className="reserve-close" type="button" onClick={onClose} aria-label="بستن"><Icon name="close" /></button>
            </div>
            <p className="muted">حداقل اطلاع قبلی {data?.notice ?? pay?.notice} ساعت است.</p>
            <div className="reserve-when">
              <button className="reserve-edit" type="button" onClick={() => { setStep(mode === "weekly" ? "plan" : "time"); setPayError(""); }}>
                <Icon name="edit" />
                تغییر زمان
              </button>
              <strong>{summary}</strong>
            </div>
            {!data?.can_book ? <a className="primary-button" href={`/accounts/login/?next=${encodeURIComponent(`/therapists/${slug}/`)}`}>ورود برای پرداخت</a> : null}
            {data?.can_book && !pay && !payError ? <FormSkeleton rows={4} /> : null}
            <Alert>{payError}</Alert>
            {data?.can_book && pay ? (
              <Checkout pay={pay} busy={busy} chargeMessage={chargeMessage} onPay={submit} onGateway={payByGateway} onCharge={async (event) => {
                event.preventDefault();
                const body = stripMoney(new FormData(event.currentTarget));
                body.set("role", "client");
                body.set("currency", pay.currency || "IRR");
                setBusy(true);
                setPayError("");
                try {
                  await api("/api/wallet/deposits/", { method: "POST", body });
                  setChargeMessage("درخواست شارژ ثبت شد. بعد از تأیید موجودی، همین‌جا با کیف پول پرداخت کنید.");
                } catch (error) {
                  setPayError(error.message);
                } finally {
                  setBusy(false);
                }
              }} />
            ) : null}
          </>
        ) : null}
        {step === "success" && chosen.length ? (
          <div className="reserve-success">
            <Icon name="check_circle" />
            <p>{pay?.message || "مبلغ به کیف آوینا پرداخت شد و جلسه رزرو شد."}</p>
            <p className="muted">{summary}</p>
            <a className="primary-button" href="/profile/wallet/">دیدن کیف پول</a>
          </div>
        ) : null}
      </div>
    </dialog>
  );
}

function TherapistDetail({ slug }) {
  const path = usePath();
  const requestedSlot = new URLSearchParams(path.split("?")[1] || "").get("slot") || "";
  const { loading, error, data } = useFetch(`/api/therapists/${slug}/`);
  const [reserveOpen, setReserveOpen] = useState(Boolean(requestedSlot));
  const [reserveMode, setReserveMode] = useState("slots");
  useEffect(() => {
    if (requestedSlot) {
      setReserveMode("slots");
      setReserveOpen(true);
    }
  }, [requestedSlot]);
  function openReserve(mode) {
    setReserveMode(mode);
    setReserveOpen(true);
  }
  function closeReserve() {
    setReserveOpen(false);
    if (!requestedSlot) return;
    window.history.replaceState({}, "", `/therapists/${slug}/`);
    window.dispatchEvent(new PopStateEvent("popstate"));
  }
  const item = data?.therapist;
  const hasTimes = (data?.weeks || []).some((week) => week.days.some((day) => day.slots.length));
  return (
    <article className="landing-section">
      <div className="landing-wrap">
        <Crumb items={[{ label: "خانه", href: "/" }, { label: "درمانگرها", href: "/therapists/" }, { label: item?.name || "درمانگر" }]} />
        <Alert>{error}</Alert>
        {loading && !item ? <DetailSkeleton /> : null}
        {item ? (
          <div className="therapist-layout">
            <div className="therapist-detail">
              <section className="profile-box">
                <h2>اطلاعات درمانگر</h2>
                <header className="therapist-detail__header">
                  {item.photo ? <img className="avatar avatar--large" src={item.photo} alt="" /> : <span className="avatar avatar--large">{item.name.slice(0, 1)}</span>}
                  <div>
                    <h1>{item.name}</h1>
                    <p className="muted">{item.approach}</p>
                  </div>
                </header>
                <dl className="profile-facts">
                  <div><dt>جنسیت</dt><dd>{item.gender || "ثبت نشده"}</dd></div>
                  <div><dt>سال تجربه</dt><dd>{item.years ? `${item.years} سال` : "ثبت نشده"}</dd></div>
                  <div><dt>رویکرد</dt><dd>{item.approach || "ثبت نشده"}</dd></div>
                  <div><dt>منطقه زمانی</dt><dd>{item.timezone_label || item.timezone || "ثبت نشده"}</dd></div>
                  <div><dt>شماره تماس</dt><dd>{item.phone || "ثبت نشده"}</dd></div>
                </dl>
              </section>
              <section className="profile-box">
                <h2>زبان‌ها</h2>
                {item.languages?.length ? <ul className="chip-list">{item.languages.map((name) => <li key={name}>{name}</li>)}</ul> : <p className="muted">ثبت نشده</p>}
              </section>
              <section className="profile-box">
                <h2>تخصص‌ها</h2>
                {item.specialties?.length ? <ul className="chip-list">{item.specialties.map((name) => <li key={name}>{name}</li>)}</ul> : <p className="muted">ثبت نشده</p>}
              </section>
              <section className="profile-box">
                <h2>تحصیلات</h2>
                {item.education?.length ? <ul className="chip-list">{item.education.map((name) => <li key={name}>{name}</li>)}</ul> : <p className="muted">ثبت نشده</p>}
              </section>
              <section className="profile-box">
                <h2>معرفی</h2>
                <p>{item.introduction || "ثبت نشده"}</p>
              </section>
              <section className="profile-box">
                <h2>اطلاعات جواز</h2>
                <dl className="profile-facts">
                  <div><dt>نوع مجوز</dt><dd>{item.license_type || "ثبت نشده"}</dd></div>
                  <div><dt>شماره مجوز</dt><dd>{item.license_number || "ثبت نشده"}</dd></div>
                  <div><dt>کشور صدور</dt><dd>{item.license_country || "ثبت نشده"}</dd></div>
                </dl>
              </section>
            </div>
            <aside className="reserve-card">
              <h2>رزرو جلسه</h2>
              <dl>
                <div><dt>شماره تماس</dt><dd>{item.phone || "ثبت نشده"}</dd></div>
                <div><dt>مدت جلسه</dt><dd>{data.duration}</dd></div>
                <div><dt>قیمت جلسه</dt><dd><MoneyFigure>{item.price}</MoneyFigure></dd></div>
              </dl>
              <button className="primary-button" type="button" onClick={() => openReserve("slots")} disabled={!hasTimes}>رزرو</button>
              <button className="secondary-button" type="button" onClick={() => openReserve("weekly")} disabled={!hasTimes}>رزرو هفتگی</button>
              {!hasTimes ? <p className="schedule-note">فعلاً وقت آزادی در ۳۰ روز آینده نیست.</p> : null}
            </aside>
            <ReserveDialog open={reserveOpen} onClose={closeReserve} data={data} slug={item.slug} initialSlotId={requestedSlot} mode={reserveMode} />
          </div>
        ) : null}
      </div>
    </article>
  );
}

function Book({ slug, slotId }) {
  useEffect(() => {
    const next = `/therapists/${decodeURIComponent(slug)}/?slot=${slotId}`;
    window.history.replaceState({}, "", next);
    window.dispatchEvent(new PopStateEvent("popstate"));
  }, [slug, slotId]);
  return null;
}

function Login() {
  const params = new URLSearchParams(window.location.search);
  const next = params.get("next") || "";
  const app = params.get("app");
  const installing = app === "client" || app === "therapist";
  async function submit(event) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    try {
      const result = await api("/api/login/", { method: "POST", body: { username: form.get("username"), password: form.get("password"), next } });
      toast("وارد شدید.", "ok", true);
      window.location.assign(result.next);
    } catch (err) {
      toast(err.message, "error");
    }
  }
  return (
    <section className="login-card">
      {installing ? (
        <>
          <p className="eyebrow">{app === "client" ? "برنامهٔ مراجع" : "برنامهٔ درمانگر"}</p>
          <h1>نصب برنامه</h1>
          <ol className="install-steps">
            <li>این صفحه را در مرورگر گوشی باز کنید. در آیفون Safari و در اندروید Chrome را استفاده کنید.</li>
            <li>منوی مرورگر را باز کنید. در Chrome «نصب برنامه» یا «افزودن به صفحهٔ اصلی» را بزنید. در Safari دکمهٔ اشتراک و سپس «افزودن به صفحهٔ اصلی» را بزنید.</li>
            <li>آیکن آوینا را از صفحهٔ اصلی باز کنید و با فرم زیر وارد شوید.</li>
          </ol>
        </>
      ) : (
        <>
          <p className="eyebrow">خوش آمدید</p>
          <h1>ورود به آوینا</h1>
          <p className="muted">برای دیدن پروفایل، وارد حساب خود شوید.</p>
        </>
      )}
      <form onSubmit={submit}>
        <label htmlFor="id_username">نام کاربری</label>
        <input id="id_username" name="username" autoComplete="username" required autoFocus />
        <label htmlFor="id_password">گذرواژه</label>
        <input id="id_password" name="password" type="password" autoComplete="current-password" required />
        <button className="primary-button" type="submit">ورود</button>
      </form>
      <p className="auth-switch">حساب ندارید؟ <a href={app === "therapist" ? "/therapist/register/" : "/accounts/register/"}>ثبت‌نام</a></p>
    </section>
  );
}

function Register() {
  const params = new URLSearchParams(window.location.search);
  const [referralCode, setReferralCode] = useState(params.get("ref") || "");
  const next = params.get("next") || "";
  async function submit(event) {
    event.preventDefault();
    const form = Object.fromEntries(new FormData(event.currentTarget).entries());
    if (next) form.next = next;
    try {
      const result = await api("/api/register/", { method: "POST", body: form });
      toast("حساب ساخته شد.", "ok", true);
      window.location.assign(result.next);
    } catch (err) {
      toast(err.message, "error");
    }
  }
  return (
    <section className="login-card">
      <p className="eyebrow">حساب مراجع</p>
      <h1>ثبت‌نام</h1>
      <form className="stack-form" onSubmit={submit}>
        <label htmlFor="first_name">نام</label>
        <input id="first_name" name="first_name" required />
        <label htmlFor="phone">شماره تماس</label>
        <input id="phone" name="phone" inputMode="tel" autoComplete="tel" />
        <label htmlFor="username">نام کاربری</label>
        <input id="username" name="username" autoComplete="username" required />
        <label htmlFor="email">ایمیل</label>
        <input id="email" name="email" type="email" required />
        <label htmlFor="password1">گذرواژه</label>
        <input id="password1" name="password1" type="password" autoComplete="new-password" required />
        <p className="field-help">حداقل ۸ نویسه، و شبیه نام یا ایمیل نباشد.</p>
        <label htmlFor="password2">تکرار گذرواژه</label>
        <input id="password2" name="password2" type="password" required />
        <label htmlFor="referral_code">کد معرف</label>
        <input id="referral_code" name="referral_code" className="ltr" dir="ltr" inputMode="numeric" autoComplete="off" spellCheck="false" value={referralCode} onChange={(event) => setReferralCode(event.target.value)} />
        <p className="field-help">اختیاری. اگر کد معرفی را کپی کرده‌اید، اینجا بچسبانید.</p>
        <button className="primary-button" type="submit">ساخت حساب</button>
      </form>
      <p className="auth-switch">حساب دارید؟ <a href={next ? `/accounts/login/?next=${encodeURIComponent(next)}` : "/accounts/login/"}>ورود</a></p>
    </section>
  );
}

function TherapistLanding() {
  const { loading, error, data } = useFetch("/api/home/?app=therapist");
  return (
    <>
      <section className="hero">
        <div className="landing-wrap">
          <p className="eyebrow">برای درمانگرها</p>
          <h1>پنل درمانگر آوینا</h1>
          <p className="hero__lead">ساعت‌ها، جلسه‌ها، رسیدها و مراجعان در یک حساب.</p>
          <div className="hero__actions">
            <a className="primary-button" href="/therapist/register/">ثبت‌نام درمانگر</a>
            <a className="secondary-button" href="/accounts/login/">ورود</a>
          </div>
        </div>
      </section>
      <InstallApp title="برنامهٔ درمانگر" detail="برای نصب، اول وارد صفحهٔ ورود درمانگر شوید." href="/accounts/login/?app=therapist&next=/therapist/home/" />
      <section className="landing-section">
        <div className="landing-wrap">
          <p className="eyebrow">شروع</p>
          <h2>مسیر ثبت‌نام</h2>
          {loading && !data ? <ListSkeleton count={3} lines={1} /> : (
            <ol className="about-points">
              {(data?.steps || []).map((step, index) => (
                <li key={step.title}><strong>{index + 1}. {step.title}</strong><span>{step.detail}</span></li>
              ))}
            </ol>
          )}
        </div>
      </section>
      <section className="landing-section landing-section--soft">
        <div className="landing-wrap">
          <h2 className="visually-hidden">قاعده‌های پنل</h2>
          <Alert>{error}</Alert>
          {loading && !data ? <StatSkeleton /> : (
            <dl className="stat-row">
              {(data?.stats || []).map((stat) => (
                <div key={stat.label}><dt>{stat.label}</dt><dd>{stat.value}</dd></div>
              ))}
            </dl>
          )}
          <p className="stat-note">این‌ها قاعده‌های پنل هستند، نه آمار زنده.</p>
        </div>
      </section>
      <section className="landing-section" id="faq">
        <div className="landing-wrap faq-layout">
          <div>
            <p className="eyebrow">پرسش‌ها</p>
            <h2>سؤال‌های رایج</h2>
          </div>
          <div className="faq-list">
            {loading && !data ? <FaqSkeleton /> : (data?.faqs || []).map((item) => (
              <details className="faq-item" key={item.question}>
                <summary>{item.question}</summary>
                <p>{item.answer}</p>
              </details>
            ))}
          </div>
        </div>
      </section>
    </>
  );
}

function ChoiceFields({ options, selected = {} }) {
  if (!options) return null;
  const languages = selected.languages || [];
  const specialties = selected.specialties || [];
  const education = selected.education || [];
  return (
    <>
      <label htmlFor="gender">جنسیت</label>
      <select id="gender" name="gender" defaultValue={selected.gender || "unspecified"}>{options.genders.map((item) => <option key={item.value} value={item.value}>{item.label}</option>)}</select>
      <fieldset>
        <legend>زبان‌ها</legend>
        <ul className="choice-grid">{options.languages.map((item) => <li key={item.value}><label><input type="checkbox" name="languages" value={item.value} defaultChecked={languages.includes(item.value)} />{item.label}</label></li>)}</ul>
      </fieldset>
      <fieldset>
        <legend>تخصص‌ها</legend>
        <ul className="choice-grid">{options.specialties.map((item) => <li key={item.value}><label><input type="checkbox" name="specialties" value={item.value} defaultChecked={specialties.includes(item.value)} />{item.label}</label></li>)}</ul>
      </fieldset>
      <fieldset>
        <legend>تحصیلات</legend>
        <ul className="choice-grid">{(options.education || []).map((item) => <li key={item.value}><label><input type="checkbox" name="education" value={item.value} defaultChecked={education.includes(item.value)} />{item.label}</label></li>)}</ul>
      </fieldset>
      <label htmlFor="approach">رویکرد</label>
      <select id="approach" name="approach" defaultValue={selected.approach || options.approaches[0]?.value}>{options.approaches.map((item) => <option key={item.value} value={item.value}>{item.label}</option>)}</select>
      <label htmlFor="license_type">نوع مجوز</label>
      <select id="license_type" name="license_type" defaultValue={selected.license_type || options.licenses[0]?.value}>{options.licenses.map((item) => <option key={item.value} value={item.value}>{item.label}</option>)}</select>
      <label htmlFor="currency">ارز</label>
      <select id="currency" name="currency" defaultValue={selected.currency || "IRR"}>{options.currencies.map((item) => <option key={item.value} value={item.value}>{item.label}</option>)}</select>
      <label htmlFor="timezone">منطقه زمانی</label>
      <select id="timezone" name="timezone" defaultValue={selected.timezone || "Asia/Tehran"}>{options.timezones.map((item) => <option key={item.value} value={item.value}>{item.label}</option>)}</select>
    </>
  );
}

function TherapistRegister() {
  const { data } = useFetch("/api/therapist-register/");
  async function submit(event) {
    event.preventDefault();
    try {
      const result = await api("/api/therapist-register/", { method: "POST", body: stripMoney(new FormData(event.currentTarget)) });
      toast("درخواست ثبت شد.", "ok", true);
      window.location.assign(result.next);
    } catch (err) {
      toast(err.message, "error");
    }
  }
  return (
    <section className="login-card login-card--wide">
      <p className="eyebrow">درمانگر</p>
      <h1>ثبت‌نام درمانگر</h1>
      <form className="stack-form" onSubmit={submit}>
        <label htmlFor="first_name">نام</label>
        <input id="first_name" name="first_name" required />
        <label htmlFor="username">نام کاربری</label>
        <input id="username" name="username" required />
        <label htmlFor="email">ایمیل</label>
        <input id="email" name="email" type="email" required />
        <label htmlFor="therapist-phone">شماره تماس</label>
        <input id="therapist-phone" name="phone" inputMode="tel" autoComplete="tel" />
        <label htmlFor="password1">گذرواژه</label>
        <input id="password1" name="password1" type="password" required />
        <label htmlFor="password2">تکرار گذرواژه</label>
        <input id="password2" name="password2" type="password" required />
        <label htmlFor="display_name">نام نمایشی</label>
        <input id="display_name" name="display_name" required />
        <label htmlFor="years_experience">سال تجربه</label>
        <input id="years_experience" name="years_experience" type="number" min="0" defaultValue="0" required />
        <label htmlFor="license_number">شماره مجوز</label>
        <input id="license_number" name="license_number" required />
        <label htmlFor="license_country">کشور صدور</label>
        <input id="license_country" name="license_country" defaultValue="ایران" required />
        <label htmlFor="license_file">فایل مجوز</label>
        <input id="license_file" name="license_file" type="file" required />
        <label htmlFor="photo">عکس</label>
        <input id="photo" name="photo" type="file" />
        <label htmlFor="introduction">معرفی</label>
        <textarea id="introduction" name="introduction" rows="4" required />
        <label htmlFor="session_price">قیمت جلسه</label>
        <MoneyInput id="session_price" name="session_price" required />
        <ChoiceFields options={data?.options} />
        <button className="primary-button" type="submit">ثبت درخواست</button>
      </form>
      <p className="auth-switch">حساب مراجع می‌خواهید؟ <a href="/accounts/register/">ثبت‌نام مراجع</a></p>
    </section>
  );
}

function seededShare() {
  const node = document.getElementById("affiliate-share");
  if (!node) return null;
  try {
    const parsed = JSON.parse(node.textContent);
    return parsed?.referral_code && parsed?.referral_url ? parsed : null;
  } catch (error) {
    return null;
  }
}

function AffiliateShareBox({ data, loading, error, titleTag: Title = "h1", pinned = false, heading = true }) {
  const [notice, setNotice] = useState("");

  async function copy(value, message) {
    try {
      await navigator.clipboard.writeText(value);
      setNotice(message);
    } catch (err) {
      setNotice("متن را دستی انتخاب کنید.");
    }
  }

  const code = data?.referral_code || "";
  const url = data?.referral_url || "";
  return (
    <section className={heading ? (pinned ? "affiliate-link affiliate-share" : "affiliate-link") : "share-sheet"} aria-labelledby={heading ? "affiliate-share-title" : undefined}>
      {heading ? <Title id="affiliate-share-title">لینک اختصاصی معرفی شما</Title> : null}
      <Alert>{error}</Alert>
      {notice ? <p className="stat-note" role="status">{notice}</p> : null}
      {loading && !data ? <p className="muted">در حال خواندن لینک معرفی…</p> : null}
      <div className="share-field">
        <label htmlFor="affiliate-code">کد معرفی</label>
        <div className="share-line">
          <button className="primary-button" type="button" disabled={!code} onClick={() => copy(code, "کد کپی شد.")}>کپی کد</button>
          <input id="affiliate-code" className="ltr" readOnly value={code} aria-label="کد معرفی" />
        </div>
      </div>
      <div className="share-field">
        <label htmlFor="affiliate-url">آدرس معرفی</label>
        <div className="share-line">
          <button className="secondary-button" type="button" disabled={!url} onClick={() => copy(url, "آدرس کپی شد.")}>کپی آدرس</button>
          <textarea id="affiliate-url" className="ltr" readOnly rows={2} value={url} aria-label="آدرس معرفی" />
        </div>
      </div>
    </section>
  );
}

function sharePair(data) {
  return {
    code: data?.referral_code || data?.code || "",
    url: data?.referral_url || data?.link || "",
  };
}

function ShareChoices({ code, url }) {
  const [notice, setNotice] = useState("");
  async function copy(value, message) {
    try {
      await navigator.clipboard.writeText(value);
      setNotice(message);
    } catch (error) {
      setNotice("متن را دستی انتخاب کنید.");
    }
  }
  async function share(data) {
    if (!navigator.share) {
      setNotice("این مرورگر اشتراک ندارد.");
      return;
    }
    try {
      await navigator.share(data);
      setNotice("");
    } catch (error) {
      if (error?.name !== "AbortError") setNotice("اشتراک انجام نشد.");
    }
  }
  return (
    <div className="share-choices">
      <div className="share-choice">
        <span>کد معرفی</span>
        <div className="share-choice__row">
          <strong className="ltr" dir="ltr">{code || "…"}</strong>
          <div className="share-choice__actions">
            <button className="share-choice__icon" type="button" aria-label="کپی کد" disabled={!code} onClick={() => copy(code, "کد کپی شد.")}><Icon name="content_copy" /></button>
            <button className="share-choice__icon" type="button" aria-label="اشتراک کد" disabled={!code} onClick={() => share({ title: "کد معرفی", text: code })}><Icon name="share" /></button>
          </div>
        </div>
      </div>
      <div className="share-choice">
        <span>آدرس معرفی</span>
        <div className="share-choice__row">
          <strong className="ltr share-choice__url" dir="ltr">{url || "…"}</strong>
          <div className="share-choice__actions">
            <button className="share-choice__icon" type="button" aria-label="کپی آدرس" disabled={!url} onClick={() => copy(url, "آدرس کپی شد.")}><Icon name="content_copy" /></button>
            <button className="share-choice__icon" type="button" aria-label="اشتراک آدرس" disabled={!url} onClick={() => share({ title: "آدرس معرفی", url })}><Icon name="share" /></button>
          </div>
        </div>
      </div>
      {notice ? <p className="stat-note" role="status">{notice}</p> : null}
    </div>
  );
}

function ShareModal({ initial, onClose }) {
  const [share, setShare] = useState(initial);
  useEffect(() => {
    if (sharePair(initial).code && sharePair(initial).url) return undefined;
    let live = true;
    api("/api/affiliate/?period=all&page=1")
      .then((body) => { if (live) setShare(body); })
      .catch(() => {});
    return () => { live = false; };
  }, [initial]);
  const { code, url } = sharePair(share || initial);
  return (
    <WalletModal title="اشتراک لینک معرفی" className="share-dialog" onClose={onClose}>
      <ShareChoices code={code} url={url} />
    </WalletModal>
  );
}

function ClientAffiliate() {
  const path = usePath();
  const [seeded] = useState(seededShare);
  const [shareOpen, setShareOpen] = useState(false);
  const { data: me } = useMe();
  const route = path.split("?")[0];
  const base = route.startsWith("/therapist/") ? "/therapist/affiliate/" : "/profile/affiliate/";
  const Shell = me?.is_therapist ? TherapistShell : ClientShell;
  const params = new URLSearchParams(window.location.search);
  const period = ["month", "last"].includes(params.get("period")) ? params.get("period") : "all";
  const status = ["registered", "idle", "sessions", "earning"].includes(params.get("status")) ? params.get("status") : "";
  const page = params.get("page") || "1";
  const query = new URLSearchParams({ period, page });
  if (status) query.set("status", status);
  const report = useFetch(`/api/affiliate/?${query}`);
  const data = report.data;
  const share = data?.referral_code ? data : seeded;

  function filterHref(next) {
    const upcoming = new URLSearchParams();
    const chosenPeriod = next.period ?? period;
    const chosenStatus = next.status ?? status;
    if (chosenPeriod !== "all") upcoming.set("period", chosenPeriod);
    if (chosenStatus) upcoming.set("status", chosenStatus);
    if (next.page) upcoming.set("page", String(next.page));
    const text = upcoming.toString();
    return `${base}${text ? `?${text}` : ""}`;
  }

  const earnings = data?.earnings || [];
  const referrals = data?.referrals;
  const badge = { earning: "approved", sessions: "confirmed", idle: "pending", registered: "completed" };

  return (
    <Shell section="affiliate">
      <div className="record-card__row">
        <div>
          <p className="eyebrow">همکاری</p>
          <h1>همکاری در معرفی</h1>
        </div>
        <button className="primary-button" type="button" onClick={() => setShareOpen(true)}>
          <Icon name="share" /> اشتراک
        </button>
      </div>
      {shareOpen ? <ShareModal initial={share || seeded} onClose={() => setShareOpen(false)} /> : null}
      <section aria-labelledby="affiliate-report-title">
        <h2 id="affiliate-report-title">گزارش</h2>
        {report.loading && !data ? <p className="muted">در حال خواندن گزارش…</p> : null}
      {data ? (
        <>
          <div className="affiliate-filters" role="group" aria-label="بازه گزارش">
            {[["all", "همه"], ["month", "این ماه"], ["last", "ماه قبل"]].map(([key, label]) => (
              <a key={key} href={filterHref({ period: key })} aria-current={period === key ? "true" : undefined}>{label}</a>
            ))}
            <label>
              وضعیت
              <select value={status} onChange={(event) => go(filterHref({ status: event.target.value }))}>
                <option value="">همه</option>
                <option value="registered">ثبت‌نام‌شده</option>
                <option value="idle">بدون جلسه</option>
                <option value="sessions">دارای جلسات</option>
                <option value="earning">دارای درآمد</option>
              </select>
            </label>
          </div>
          <div className="affiliate-kpis">
            <article><span>تعداد افراد معرفی‌شده</span><strong>{new Intl.NumberFormat("fa-IR").format(data.total_referrals)}</strong></article>
            <article><span>تعداد جلسات برگزارشده</span><strong>{new Intl.NumberFormat("fa-IR").format(data.completed_sessions)}</strong></article>
            <article><span>تعداد جلسات تأییدشده</span><strong>{new Intl.NumberFormat("fa-IR").format(data.confirmed_sessions)}</strong></article>
            <article>
              <span>کل درآمد همکاری</span>
              {earnings.length ? earnings.map((row) => (
                <strong key={row.currency}><MoneyFigure unit={row.display_unit} amount={commaNumber(row.display_earned)} /></strong>
              )) : <strong>۰</strong>}
            </article>
          </div>
          <h2>گزارش معرفی‌ها</h2>
          {referrals?.count ? (
            <div className="affiliate-table-wrap">
              <table className="affiliate-table">
                <thead>
                  <tr>
                    <th>شناسه</th>
                    <th>تاریخ ثبت</th>
                    <th>جلسه‌های برگزارشده</th>
                    <th>جلسه‌های مشمول</th>
                    <th>درآمد</th>
                    <th>وضعیت</th>
                  </tr>
                </thead>
                <tbody>
                  {referrals.results.map((row) => (
                    <tr key={row.id}>
                      <td>{new Intl.NumberFormat("fa-IR").format(row.id)}</td>
                      <td>{new Intl.DateTimeFormat("fa-IR", { dateStyle: "medium", timeZone: "Asia/Tehran" }).format(new Date(row.registered_at))}</td>
                      <td>{new Intl.NumberFormat("fa-IR").format(row.completed_sessions)}</td>
                      <td>{new Intl.NumberFormat("fa-IR").format(row.eligible_sessions)}</td>
                      <td className="money-cell">{row.earnings.length ? row.earnings.map((item) => <MoneyFigure key={item.display_unit} unit={item.display_unit} amount={commaNumber(item.display_amount)} />) : "—"}</td>
                      <td><Badge status={badge[row.status]}>{row.status_label}</Badge></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : (
            <p className="empty-state">هنوز کسی را معرفی نکرده‌اید. لینک اختصاصی خود را با دوستانتان به اشتراک بگذارید.</p>
          )}
          {referrals?.pages > 1 ? (
            <div className="hero__actions">
              {referrals.page > 1 ? <a className="secondary-button" href={filterHref({ page: referrals.page - 1 })}>صفحه قبل</a> : null}
              {referrals.page < referrals.pages ? <a className="secondary-button" href={filterHref({ page: referrals.page + 1 })}>صفحه بعد</a> : null}
            </div>
          ) : null}
          <h2>خلاصه درآمد</h2>
          {earnings.length ? earnings.map((row) => (
            <div className="affiliate-link" key={row.currency}>
              <p>کسب‌شده: <MoneyFigure unit={row.display_unit} amount={commaNumber(row.display_earned)} /></p>
              <p>قابل پرداخت: <MoneyFigure unit={row.display_unit} amount={commaNumber(row.display_available)} /></p>
              <p>پرداخت‌شده: <MoneyFigure unit={row.display_unit} amount={commaNumber(row.display_paid)} /></p>
              <p>در انتظار: <MoneyFigure unit={row.display_unit} amount={commaNumber(row.display_pending)} /></p>
              <p>برگشت‌خورده: <MoneyFigure unit={row.display_unit} amount={commaNumber(row.display_reversed)} /></p>
            </div>
          )) : <p className="muted">هنوز درآمدی ثبت نشده است.</p>}
        </>
      ) : null}
      </section>
    </Shell>
  );
}

function ClientOverview() {
  const { data: me } = useMe();
  const { loading, error, data, reload } = useFetch("/api/client/home/");
  const cards = [
    ["جلسه‌های من", "/profile/sessions/", "event"],
    ["کیف پول", "/profile/wallet/", "account_balance_wallet"],
    ["اعلانات", "/profile/notifications/", "notifications"],
    ["پیدا کردن درمانگر", "/therapists/", "search"],
  ];
  async function saveMood(event) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    try {
      const result = await api("/api/client/home/", { method: "POST", body: { emoji: form.get("emoji"), word: form.get("word") } });
      toast(result.message);
      reload();
    } catch (err) {
      toast(err.message, "error");
    }
  }
  async function finish(id) {
    try {
      const result = await api(`/api/client/tasks/${id}/done/`, { method: "POST", body: {} });
      toast(result.message);
      reload();
    } catch (err) {
      toast(err.message, "error");
    }
  }
  return (
    <ClientShell section="overview">
      <p className="eyebrow">فضای شخصی شما</p>
      <h1>نمای کلی</h1>
      <p className="welcome-line"><span className="material-symbols-outlined" aria-hidden="true">waving_hand</span>سلام، {me?.name || ""}</p>
      <Alert>{error}</Alert>
      {loading && !data ? (
        <>
          <section className="record-card"><FormSkeleton rows={2} /></section>
          <ListSkeleton count={2} />
        </>
      ) : null}
      {data ? (
        <>
          <section className="record-card">
            <h2>حال امروز</h2>
            <form className="stack-form" key={`${data.mood?.emoji || ""}-${data.mood?.word || ""}`} onSubmit={saveMood}>
              <div className="choice-grid" role="radiogroup" aria-label="حال امروز">
                {(data.moods || []).map((item) => (
                  <label key={item.emoji}>
                    <input type="radio" name="emoji" value={item.emoji} defaultChecked={data.mood?.emoji === item.emoji} required />
                    {item.emoji} {item.label}
                  </label>
                ))}
              </div>
              <label htmlFor="mood-word">یک کلمه</label>
              <input id="mood-word" name="word" maxLength={40} defaultValue={data.mood?.word || ""} required />
              <button className="primary-button" type="submit">ثبت حال</button>
            </form>
          </section>
          <section>
            <h2>کارهای روزانه</h2>
            <div className="panel-grid">
              {(data.tasks || []).map((item) => (
                <article className="record-card" key={item.id}>
                  <div className="record-card__row"><strong>{item.title}</strong><Badge status={item.status}>{item.status_label}</Badge></div>
                  <p className="muted">{item.kind}</p>
                  <p>{item.body}</p>
                  {item.reward ? <p className="reward">{item.reward}</p> : null}
                  {item.done ? null : <button className="secondary-button" type="button" onClick={() => finish(item.id)}>انجام شد</button>}
                </article>
              ))}
            </div>
            {!data.tasks.length ? <p className="empty-state">برای امروز کاری نیست.</p> : null}
          </section>
        </>
      ) : null}
      <div className="overview-grid">
        {cards.map(([title, href, icon]) => (
          <a className="overview-card" key={title} href={href}>
            <span className="overview-card__icon material-symbols-outlined" aria-hidden="true">{icon}</span>
            <span>{title}</span>
          </a>
        ))}
      </div>
    </ClientShell>
  );
}

function ClientAccount({ tab = "info" }) {
  const { loading, error, data, reload } = useFetch("/api/client/account/");
  async function submit(event) {
    event.preventDefault();
    const form = Object.fromEntries(new FormData(event.currentTarget).entries());
    try {
      const result = await api("/api/client/account/", { method: "POST", body: { ...form, telegram_username: form.telegram } });
      toast(result.message);
      reload();
    } catch (err) {
      toast(err.message, "error");
    }
  }
  return (
    <ClientShell section="account">
      <p className="eyebrow">حساب</p>
      <h1>حساب کاربری</h1>
      <AccountTabs infoHref="/profile/account/" bankHref="/profile/bank/" tab={tab} />
      {tab === "bank" ? <BankAccounts role="client" /> : null}
      {tab === "info" && loading && !data ? <FormSkeleton rows={3} /> : null}
      {tab === "info" ? <Alert>{error}</Alert> : null}
      {tab === "bank" || !data ? null : (
        <form className="stack-form" onSubmit={submit}>
          <label htmlFor="account-name">نام</label>
          <input id="account-name" name="first_name" defaultValue={data.first_name} required />
          <label htmlFor="account-phone">شماره تماس</label>
          <input id="account-phone" name="phone" inputMode="tel" autoComplete="tel" defaultValue={data.phone || ""} />
          <label htmlFor="account-email">ایمیل</label>
          <input id="account-email" name="email" type="email" defaultValue={data.email} required />
          <label htmlFor="account-telegram">تلگرام</label>
          <input id="account-telegram" name="telegram" defaultValue={data.telegram} autoComplete="off" placeholder="username" />
          <p className="field-help">نام کاربری تلگرام، بدون @. اعلان‌ها در خود برنامه می‌آیند.</p>
          <button className="primary-button" type="submit">ذخیره</button>
        </form>
      )}
    </ClientShell>
  );
}

function ClientSessions() {
  const path = usePath();
  const params = new URLSearchParams(path.split("?")[1] || "");
  const year = params.get("year") || "";
  const month = params.get("month") || "";
  const openList = params.get("view") === "list" || (params.get("view") !== "calendar" && window.location.hash.startsWith("#booking-"));
  const view = openList ? "list" : "calendar";
  const { loading, error, data, reload } = useFetch(`/api/client/sessions/?year=${year}&month=${month}`);
  function pageHref(nextView, nextYear = year, nextMonth = month) {
    const upcoming = new URLSearchParams();
    if (nextView === "list") upcoming.set("view", "list");
    if (nextYear) upcoming.set("year", String(nextYear));
    if (nextMonth) upcoming.set("month", String(nextMonth));
    const text = upcoming.toString();
    return `/profile/sessions/${text ? `?${text}` : ""}`;
  }
  const careTherapists = [];
  (data?.bookings || []).forEach((item) => {
    if (item.care_active && item.therapist_id && !careTherapists.some((row) => row.id === item.therapist_id)) {
      careTherapists.push({ id: item.therapist_id, name: item.therapist });
    }
  });
  async function cancel(id) {
    try {
      const result = await api("/api/client/sessions/", { method: "POST", body: { booking: id } });
      toast(result.message);
      go(path);
    } catch (err) {
      toast(err.message, "error");
    }
  }
  const calendar = data?.calendar;
  const bookings = data?.bookings || [];
  return (
    <ClientShell section="sessions">
      <p className="eyebrow">جلسه‌ها</p>
      <h1>جلسه‌های من</h1>
      <nav className="account-tabs" aria-label="نمای جلسه‌ها">
        <a className={view === "calendar" ? "is-active" : ""} href={pageHref("calendar")} aria-current={view === "calendar" ? "page" : undefined}>تقویم</a>
        <a className={view === "list" ? "is-active" : ""} href={pageHref("list")} aria-current={view === "list" ? "page" : undefined}>فهرست</a>
      </nav>
      <Alert>{error}</Alert>
      {loading && !data ? (view === "calendar" ? <CalendarSkeleton /> : <ListSkeleton />) : null}
      {view === "calendar" && calendar ? (
        <div data-session-calendar>
          <div className="calendar-head">
            <a className="secondary-button" href={pageHref("calendar", calendar.prev.year, calendar.prev.month)}>ماه قبل</a>
            <strong>{calendar.title}</strong>
            <a className="secondary-button" href={pageHref("calendar", calendar.next.year, calendar.next.month)}>ماه بعد</a>
          </div>
          <div className="calendar">
            {calendar.weekdays.map((name) => <span className="calendar__name" key={name}>{name}</span>)}
            {calendar.weeks.flat().map((day, index) => (
              day ? (
                <div className="calendar__day" key={`${day.day}-${index}`}>
                  <strong>{day.day}</strong>
                  {day.items.map((item) => (
                    <span className="calendar-session" key={`${item.time}-${item.name}`}>
                      <small>{item.name}</small>
                      <Badge status={item.status}>{item.time}</Badge>
                      {item.meet_url ? <a href={item.meet_url} target="_blank" rel="noopener">ورود</a> : null}
                    </span>
                  ))}
                </div>
              ) : <div className="calendar__day is-empty" key={`empty-${index}`} />
            ))}
          </div>
        </div>
      ) : null}
      {view === "list" && data ? (
        bookings.length ? (
          <div className="panel-grid">
            {bookings.map((item) => (
              <article className="record-card" id={`booking-${item.id}`} key={item.id}>
                <div className="record-card__row">
                  <strong>{item.therapist}</strong>
                  <Badge status={item.status}>{item.status_label}</Badge>
                </div>
                <p>{item.date}، ساعت {item.time}</p>
                {item.meet_url || item.calendar_url ? (
                  <div className="session-actions">
                    {item.meet_url ? <a className="primary-button" href={item.meet_url} target="_blank" rel="noopener">ورود به جلسه</a> : null}
                    {item.calendar_url ? <a className="secondary-button" href={item.calendar_url} target="_blank" rel="noopener">افزودن به تقویم گوگل</a> : null}
                  </div>
                ) : null}
                {item.can_cancel ? <button className="danger-button" type="button" onClick={() => cancel(item.id)}>لغو جلسه</button> : null}
                {item.recording?.available ? <RecordingBlock booking={item} onChange={reload} /> : null}
              </article>
            ))}
          </div>
        ) : <p className="empty-state">هنوز جلسه‌ای ندارید.</p>
      ) : null}
      {careTherapists.length ? (
        <>
          <h2>همکاری با درمانگر</h2>
          <div className="panel-grid">
            {careTherapists.map((row) => (
              <article className="record-card" key={row.id}>
                <div className="record-card__row"><strong>{row.name}</strong></div>
                <EndCare body={{ therapist: row.id }} onDone={reload} />
              </article>
            ))}
          </div>
        </>
      ) : null}
    </ClientShell>
  );
}

function Notes({ path, section, shell: Shell }) {
  const route = usePath();
  const box = new URLSearchParams(route.split("?")[1] || "").get("box") === "read" ? "read" : "unread";
  const base = path.startsWith("/api/therapist/") ? "/therapist/notifications/" : "/profile/notifications/";
  const { loading, error, data } = useFetch(`${path}?box=${box}`);
  async function markRead(item, event) {
    if (item.status !== "unread") return;
    event.preventDefault();
    try {
      await api(path, { method: "POST", body: { id: item.id } });
    } catch (err) {
      toast(err.message, "error");
      return;
    }
    if (item.link) window.location.assign(item.link);
    else go(`${base}?box=read`);
  }
  return (
    <Shell section={section}>
      <p className="eyebrow">خبرها</p>
      <h1>اعلانات</h1>
      <nav className="account-tabs" aria-label="وضعیت اعلان">
        <a className={box === "unread" ? "is-active" : ""} href={base} aria-current={box === "unread" ? "page" : undefined}>خوانده‌نشده</a>
        <a className={box === "read" ? "is-active" : ""} href={`${base}?box=read`} aria-current={box === "read" ? "page" : undefined}>خوانده‌شده</a>
      </nav>
      {box === "read" ? <p className="muted">فقط ۳۰ روز اخیر.</p> : null}
      <Alert>{error}</Alert>
      {loading && !data ? <ListSkeleton /> : null}
      <div className="panel-grid">
        {(data?.notes || []).map((item) => {
          const body = (
            <>
              <div className="record-card__row"><strong>{item.title}</strong><Badge status={item.status}>{item.status_label}</Badge></div>
              <p className="muted">{item.when}</p>
              <p>{item.body}</p>
            </>
          );
          if (item.link) return <a className="record-card" href={item.link} key={item.id} onClick={(event) => markRead(item, event)}>{body}</a>;
          return (
            <article className="record-card" key={item.id}>
              {body}
              {item.status === "unread" ? <button className="secondary-button" type="button" onClick={(event) => markRead(item, event)}>خواندم</button> : null}
            </article>
          );
        })}
      </div>
      {data && !data.notes.length ? <p className="empty-state">{box === "read" ? "در ۳۰ روز اخیر خبر خوانده‌شده‌ای نیست." : "خبر خوانده‌نشده‌ای نیست."}</p> : null}
    </Shell>
  );
}

function TherapistToday() {
  const { loading, error, data } = useFetch("/api/therapist/home/");
  return (
    <TherapistShell section="today">
      <p className="eyebrow">پنل درمانگر</p>
      <h1>امروز</h1>
      <Alert>{error}</Alert>
      {loading && !data ? (
        <>
          <ListSkeleton count={2} />
          <ListSkeleton count={2} lines={1} />
        </>
      ) : null}
      {data ? <h2>جلسه‌های امروز</h2> : null}
      {(data?.sessions || []).map((item) => (
        <article className="record-card" key={item.id}>
          <div className="record-card__row"><strong>{item.client}</strong><Badge status={item.status}>{item.status_label}</Badge></div>
          <p>{item.time}</p>
          {item.prep ? <p>{item.prep}</p> : null}
        </article>
      ))}
      {data && !data.sessions.length ? <p className="empty-state">برای امروز جلسه‌ای نیست.</p> : null}
      {data ? <h2>کارهای امروز</h2> : null}
      {(data?.tasks || []).map((item) => (
        <article className="record-card" key={item.id}>
          <div className="record-card__row"><strong>{item.title}</strong><Badge status={item.status}>{item.status_label}</Badge></div>
          <p>{item.client} · {item.kind}</p>
        </article>
      ))}
      {data && !data.tasks.length ? <p className="empty-state">برای امروز کاری نفرستاده‌اید. از بخش کارها می‌توانید تمرین یا یادآور بسازید.</p> : null}
    </TherapistShell>
  );
}

function TherapistStudents() {
  const { loading, error, data } = useFetch("/api/therapist/students/");
  return (
    <TherapistShell section="students">
      <div className="record-card__row"><h1>دانشجوها</h1><a className="primary-button" href="/therapist/students/add/">مراجع تازه</a></div>
      <Alert>{error}</Alert>
      {loading && !data ? <ListSkeleton lines={1} /> : null}
      <div className="panel-grid">
        {(data?.students || []).map((item) => <a className="record-card" key={item.id} href={`/therapist/students/${item.id}/`}><strong>{item.name}</strong></a>)}
      </div>
    </TherapistShell>
  );
}

function AddStudent() {
  async function submit(event) {
    event.preventDefault();
    const form = Object.fromEntries(new FormData(event.currentTarget).entries());
    try {
      const result = await api("/api/therapist/students/add/", { method: "POST", body: form });
      toast(result.message, "ok", true);
      window.location.assign(result.next);
    } catch (err) {
      toast(err.message, "error");
    }
  }
  return (
    <TherapistShell section="students">
      <h1>مراجع تازه</h1>
      <form className="stack-form" onSubmit={submit}>
        <label htmlFor="student-name">نام</label>
        <input id="student-name" name="first_name" required />
        <label htmlFor="student-username">نام کاربری</label>
        <input id="student-username" name="username" required />
        <label htmlFor="student-email">ایمیل</label>
        <input id="student-email" name="email" type="email" required />
        <label htmlFor="student-password">گذرواژهٔ اولیه</label>
        <input id="student-password" name="password" type="password" required />
        <button className="primary-button" type="submit">افزودن</button>
      </form>
    </TherapistShell>
  );
}

function Crm({ userId }) {
  const { loading, error, data, reload } = useFetch(`/api/therapist/students/${userId}/`);
  async function submit(event) {
    event.preventDefault();
    const form = Object.fromEntries(new FormData(event.currentTarget).entries());
    try {
      const result = await api(`/api/therapist/students/${userId}/`, { method: "POST", body: form });
      toast(result.message);
    } catch (err) {
      toast(err.message, "error");
    }
  }
  const record = data?.record;
  return (
    <TherapistShell section="students">
      <h1>{data?.client?.name || "پرونده"}</h1>
      <Alert>{error}</Alert>
      {loading && !data ? (
        <>
          <FormSkeleton rows={4} />
          <ListSkeleton count={2} lines={1} />
        </>
      ) : null}
      {record ? (
        <form className="stack-form" onSubmit={submit}>
          <label htmlFor="notes">یادداشت</label>
          <textarea id="notes" name="notes" rows="4" defaultValue={record.notes} />
          <label htmlFor="mind_map">نقشهٔ ذهن</label>
          <textarea id="mind_map" name="mind_map" rows="4" defaultValue={record.mind_map} />
          <label htmlFor="reports">گزارش‌ها</label>
          <textarea id="reports" name="reports" rows="4" defaultValue={record.reports} />
          <label htmlFor="pre_session_summary">خلاصهٔ پیش از جلسه</label>
          <textarea id="pre_session_summary" name="pre_session_summary" rows="4" defaultValue={record.pre_session_summary} />
          <button className="primary-button" type="submit">ذخیرهٔ پرونده</button>
        </form>
      ) : null}
      {data ? <h2>جلسه‌ها</h2> : null}
      {(data?.sessions || []).map((item) => (
        <article className="record-card" key={item.id}>
          <div className="record-card__row"><strong>{item.date}، {item.time}</strong><Badge status={item.status}>{item.status_label}</Badge></div>
          {item.recording?.available ? <RecordingBlock booking={item} onChange={reload} /> : null}
        </article>
      ))}
      {data?.care_active ? (
        <article className="record-card">
          <div className="record-card__row"><strong>همکاری با این مراجع</strong></div>
          <EndCare body={{ client: /^\d+$/.test(String(userId)) ? Number(userId) : userId }} onDone={reload} />
        </article>
      ) : null}
      {data ? <h2>حال</h2> : null}
      {(data?.moods || []).map((item, index) => <p key={`${item.when}-${index}`}>{item.when}: {item.emoji} {item.word}</p>)}
    </TherapistShell>
  );
}

function Caseload() {
  const path = usePath();
  const client = new URLSearchParams(path.split("?")[1] || "").get("client") || "";
  const { loading, error, data } = useFetch(`/api/therapist/caseload/?client=${client}`);
  return (
    <TherapistShell section="caseload">
      <h1>حال مراجعان</h1>
      <Alert>{error}</Alert>
      {loading && !data ? <ListSkeleton count={4} lines={1} /> : null}
      <nav className="section-links">
        <a href="/therapist/caseload/">همه</a>
        {(data?.students || []).map((item) => <a key={item.id} href={`/therapist/caseload/?client=${item.id}`}>{item.name}</a>)}
      </nav>
      <ul className="choice-grid">
        {(data?.summary || []).map((item) => <li key={item.emoji}>{item.emoji} {item.label}: {item.count}</li>)}
      </ul>
      {(data?.logs || []).map((item) => <p key={item.id}>{item.when} · {item.client}: {item.emoji} {item.word}</p>)}
      {(data?.quiet || []).map((item) => <p key={item.id} className="muted">{item.name} این هفته حالی ثبت نکرده است.</p>)}
    </TherapistShell>
  );
}

function Tasks() {
  const { loading, error, data } = useFetch("/api/therapist/tasks/");
  async function submit(event) {
    event.preventDefault();
    const form = Object.fromEntries(new FormData(event.currentTarget).entries());
    try {
      const result = await api("/api/therapist/tasks/", { method: "POST", body: form });
      toast(result.message);
      go("/therapist/tasks/");
    } catch (err) {
      toast(err.message, "error");
    }
  }
  return (
    <TherapistShell section="tasks">
      <h1>کارها</h1>
      <Alert>{error}</Alert>
      {loading && !data ? (
        <>
          <FormSkeleton rows={4} />
          <ListSkeleton />
        </>
      ) : null}
      {data ? <form className="stack-form" onSubmit={submit}>
        <label htmlFor="task-client">مراجع</label>
        <select id="task-client" name="client" required>
          {(data?.clients || []).map((item) => <option key={item.id} value={item.id}>{item.name}</option>)}
        </select>
        <label htmlFor="task-kind">نوع</label>
        <select id="task-kind" name="kind"><option value="practice">تمرین</option><option value="reminder">یادآور</option></select>
        <label htmlFor="task-title">عنوان</label>
        <input id="task-title" name="title" required />
        <label htmlFor="task-body">شرح</label>
        <textarea id="task-body" name="body" rows="3" required />
        <label htmlFor="task-reward">پاداش</label>
        <input id="task-reward" name="reward" />
        <label htmlFor="task-due">تاریخ</label>
        <input id="task-due" name="due_on" type="date" required />
        <button className="primary-button" type="submit">ثبت کار</button>
      </form> : null}
      <div className="panel-grid">
        {(data?.tasks || []).map((item) => (
          <article className="record-card" id={`task-${item.id}`} key={item.id}>
            <div className="record-card__row"><strong>{item.title}</strong><Badge status={item.status}>{item.status_label}</Badge></div>
            <p className="muted">{item.kind}</p>
            <p>{item.client} · {item.due}</p>
            <p>{item.body}</p>
            {item.reward ? <p className="reward">{item.reward}</p> : null}
          </article>
        ))}
      </div>
    </TherapistShell>
  );
}

function SessionPayments({ hidden = false }) {
  const { loading, error, data } = useFetch("/api/therapist/income/");
  const groups = [
    ["دریافت‌شده", data?.received || []],
    ["در انتظار", data?.pending || []],
    ["بازپرداخت", data?.refunded || []],
  ];
  return (
    <section>
      <h2>پرداخت جلسه‌ها</h2>
      <Alert>{error}</Alert>
      {loading && !data ? <ListSkeleton /> : null}
      {data ? (data.totals || []).map((item) => <p key={item.currency}><strong><MoneyFigure hidden={hidden}>{item.label}</MoneyFigure></strong></p>) : null}
      {data ? groups.map(([title, rows]) => (
        <section key={title}>
          <h3>{title}</h3>
          {rows.map((item) => (
            <article className="record-card" key={item.id}>
              <div className="record-card__row"><strong><MoneyFigure hidden={hidden}>{item.amount}</MoneyFigure></strong><Badge status={item.status}>{item.status_label}</Badge></div>
              <p>{item.client} · {item.reference}</p>
            </article>
          ))}
          {!rows.length ? <p className="empty-state">موردی نیست.</p> : null}
        </section>
      )) : null}
    </section>
  );
}

function TherapistProfile({ tab = "info" }) {
  const { loading, error, data } = useFetch("/api/therapist/profile/");
  const profile = data?.profile;
  async function submit(event) {
    event.preventDefault();
    try {
      const result = await api("/api/therapist/profile/", { method: "POST", body: stripMoney(new FormData(event.currentTarget)) });
      toast(result.message);
    } catch (err) {
      toast(err.message, "error");
    }
  }
  return (
    <TherapistShell section="profile">
      <h1>حساب کاربری</h1>
      <AccountTabs infoHref="/therapist/profile/" bankHref="/therapist/bank/" tab={tab} />
      {tab === "bank" ? <BankAccounts role="therapist" /> : null}
      {tab === "info" ? <Alert>{error}</Alert> : null}
      {tab === "info" && loading && !profile ? <FormSkeleton rows={6} /> : null}
      {tab === "info" && profile ? <p><Badge status={profile.status}>{profile.status_label}</Badge></p> : null}
      {tab === "info" && profile?.rejection ? <p className="form-error">علت رد: {profile.rejection}</p> : null}
      {tab === "info" && profile?.google_email ? <p>تقویم گوگل وصل است: {profile.google_email}</p> : null}
      {tab === "info" && profile && !profile.google_email ? <p><a className="secondary-button" href="/therapist/calendar/connect/" data-reload="true">اتصال تقویم گوگل</a></p> : null}
      {tab === "info" && profile ? (
        <form className="stack-form" onSubmit={submit}>
          <label htmlFor="display_name">نام نمایشی</label>
          <input id="display_name" name="display_name" defaultValue={profile.display_name} required />
          <label htmlFor="years_experience">سال تجربه</label>
          <input id="years_experience" name="years_experience" type="number" defaultValue={profile.years_experience} required />
          <label htmlFor="license_number">شماره مجوز</label>
          <input id="license_number" name="license_number" defaultValue={profile.license_number} required />
          <label htmlFor="license_country">کشور صدور</label>
          <input id="license_country" name="license_country" defaultValue={profile.license_country} required />
          <label htmlFor="phone">شماره تماس</label>
          <input id="phone" name="phone" defaultValue={profile.phone || ""} inputMode="tel" />
          <label htmlFor="introduction">معرفی</label>
          <textarea id="introduction" name="introduction" rows="4" defaultValue={profile.introduction} required />
          <label htmlFor="session_price">قیمت جلسه</label>
          <MoneyInput id="session_price" name="session_price" defaultValue={profile.session_price} required />
          <label htmlFor="photo">عکس</label>
          <input id="photo" name="photo" type="file" />
          <label htmlFor="license_file">فایل مجوز</label>
          <input id="license_file" name="license_file" type="file" />
          <ChoiceFields options={data.options} selected={profile} />
          <button className="primary-button" type="submit">ذخیره</button>
        </form>
      ) : null}
    </TherapistShell>
  );
}

function HourGrid({ rows, dayNames, chosen, onChange }) {
  const values = rows.flatMap((row) => row.cells.map((cell) => cell.value));
  const allOn = values.length > 0 && values.every((value) => chosen.has(value));
  const someOn = values.some((value) => chosen.has(value));
  function setMany(targets, on) {
    const next = new Set(chosen);
    targets.forEach((value) => (on ? next.add(value) : next.delete(value)));
    onChange(next);
  }
  return (
    <div className="hour-grid" role="group" aria-label="ساعت‌های هفتگی">
      <label className="hour-grid__toggle">
        <input type="checkbox" checked={allOn} ref={(node) => { if (node) node.indeterminate = someOn && !allOn; }} onChange={() => setMany(values, !allOn)} aria-label="همه ساعت‌ها" />
        <span>همه</span>
      </label>
      {dayNames.map((name, index) => {
        const dayValues = rows.map((row) => row.cells[index].value);
        const dayOn = dayValues.every((value) => chosen.has(value));
        const daySome = dayValues.some((value) => chosen.has(value));
        return (
          <label className="hour-grid__toggle" key={name}>
            <input type="checkbox" checked={dayOn} ref={(node) => { if (node) node.indeterminate = daySome && !dayOn; }} onChange={() => setMany(dayValues, !dayOn)} aria-label={`همه ساعت‌های ${name}`} />
            <strong>{name}</strong>
          </label>
        );
      })}
      {rows.map((row) => (
        <span key={row.time} style={{ display: "contents" }}>
          <span>{row.time}</span>
          {row.cells.map((cell) => (
            <label key={cell.value}>
              <input type="checkbox" name="cells" value={cell.value} checked={chosen.has(cell.value)} onChange={() => {
                const next = new Set(chosen);
                if (next.has(cell.value)) next.delete(cell.value);
                else next.add(cell.value);
                onChange(next);
              }} />
            </label>
          ))}
        </span>
      ))}
    </div>
  );
}

function Hours() {
  const { loading, error, data } = useFetch("/api/therapist/hours/");
  const [chosen, setChosen] = useState(() => new Set());
  useEffect(() => {
    if (!data?.rows) return;
    const next = new Set();
    data.rows.forEach((row) => row.cells.forEach((cell) => { if (cell.checked) next.add(cell.value); }));
    setChosen(next);
  }, [data]);
  async function save(event) {
    event.preventDefault();
    try {
      const result = await api("/api/therapist/hours/", { method: "POST", body: { "save-hours": "1", cells: [...chosen] } });
      toast(result.message);
      go("/therapist/hours/");
    } catch (err) {
      toast(err.message, "error");
    }
  }
  async function closeDay(event) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    try {
      const result = await api("/api/therapist/hours/", { method: "POST", body: { on: form.get("on"), all_day: form.get("all_day") === "on", start: form.get("start") } });
      toast(result.message);
      go("/therapist/hours/");
    } catch (err) {
      toast(err.message, "error");
    }
  }
  async function remove(id) {
    try {
      const result = await api("/api/therapist/hours/", { method: "POST", body: { "delete-closure": id } });
      toast(result.message);
      go("/therapist/hours/");
    } catch (err) {
      toast(err.message, "error");
    }
  }
  return (
    <TherapistShell section="hours">
      <h1>ساعت‌های من</h1>
      <p className="muted">شبکه از ۹ تا ۲۲ با گام ۳۰ دقیقه است.</p>
      <Alert>{error}</Alert>
      {loading && !data ? <HoursSkeleton /> : null}
      {data ? <p>وقت آزاد الان: {data.open_count}</p> : null}
      {data ? (
        <form onSubmit={save}>
          <HourGrid rows={data.rows} dayNames={data.day_names} chosen={chosen} onChange={setChosen} />
          <button className="primary-button" type="submit">ذخیرهٔ ساعت‌ها</button>
        </form>
      ) : null}
      <h2>بستن روز یا ساعت</h2>
      <form className="stack-form" onSubmit={closeDay}>
        <label htmlFor="on">تاریخ شمسی</label>
        <input id="on" name="on" placeholder="1404-08-21" required />
        <label><input type="checkbox" name="all_day" /> بستن همهٔ روز</label>
        <label htmlFor="start">ساعت</label>
        <select id="start" name="start"><option value="">یک ساعت</option>{(data?.times || []).map((item) => <option key={item}>{item}</option>)}</select>
        <button className="secondary-button" type="submit">ثبت استثنا</button>
      </form>
      {(data?.closures || []).map((item) => (
        <p key={item.id}>{item.label} <button className="danger-button" type="button" onClick={() => remove(item.id)}>حذف</button></p>
      ))}
    </TherapistShell>
  );
}

function TherapistSessions() {
  const { loading, error, data, reload } = useFetch("/api/therapist/sessions/");
  async function act(booking, action, extra = {}) {
    try {
      const result = await api("/api/therapist/sessions/", { method: "POST", body: { booking, action, ...extra } });
      toast(result.message);
      go("/therapist/sessions/");
    } catch (err) {
      toast(err.message, "error");
    }
  }
  function Card({ item }) {
    return (
      <article className="record-card" id={`booking-${item.id}`} key={item.id}>
        <div className="record-card__row"><strong>{item.client}</strong><Badge status={item.status}>{item.status_label}</Badge></div>
        <p>{item.date}، ساعت {item.time} · <MoneyFigure>{item.price}</MoneyFigure></p>
        {item.note ? <p>{item.note}</p> : null}
        {item.receipt ? <p>رسید {item.receipt.reference}: <Badge status={item.receipt.status}>{item.receipt.status_label}</Badge></p> : null}
        {item.receipt?.file ? <a className="secondary-button" href={item.receipt.file}>فایل رسید</a> : null}
        <div className="button-row">
          {item.status === "awaiting" && item.receipt?.reference !== "WALLET" ? <button className="primary-button" type="button" onClick={() => act(item.id, "accept")}>تأیید رسید</button> : null}
          {item.status === "awaiting" && item.receipt?.reference !== "WALLET" ? <button className="danger-button" type="button" onClick={() => act(item.id, "reject")}>رد رسید</button> : null}
          {item.status === "awaiting" || item.status === "confirmed" ? <button className="danger-button" type="button" onClick={() => act(item.id, "cancel")}>لغو</button> : null}
          {item.status === "confirmed" ? <button className="secondary-button" type="button" onClick={() => act(item.id, "complete")}>انجام شد</button> : null}
        </div>
        <form className="stack-form" onSubmit={(event) => { event.preventDefault(); const form = new FormData(event.currentTarget); act(item.id, "update", { meet_url: form.get("meet_url"), summary: form.get("summary") }); }}>
          <label htmlFor={`meet-${item.id}`}>پیوند ورود</label>
          <input id={`meet-${item.id}`} name="meet_url" type="url" defaultValue={item.meet_url} />
          <label htmlFor={`summary-${item.id}`}>خلاصه برای مراجع</label>
          <textarea id={`summary-${item.id}`} name="summary" rows="3" defaultValue={item.summary} />
          <button className="secondary-button" type="submit">ذخیرهٔ جلسه</button>
        </form>
        {item.recording?.available ? <RecordingBlock booking={item} onChange={reload} /> : null}
      </article>
    );
  }
  return (
    <TherapistShell section="sessions">
      <h1>جلسه‌ها</h1>
      <Alert>{error}</Alert>
      {loading && !data ? <ListSkeleton count={2} lines={3} /> : null}
      {data ? <h2>پیشِ رو</h2> : null}
      <div className="panel-grid">{(data?.upcoming || []).map((item) => Card({ item }))}</div>
      {data ? <h2>گذشته</h2> : null}
      <div className="panel-grid">{(data?.earlier || []).map((item) => Card({ item }))}</div>
    </TherapistShell>
  );
}

function formatOfferMoney(value, currency) {
  const number = Number(value);
  if (!Number.isFinite(number)) return "—";
  const text = commaNumber(number, currency === "IRR" ? 0 : 2);
  if (currency === "IRR") return `ریال ${text}`;
  if (currency === "EUR") return `یورو ${text}`;
  return `دلار ${text}`;
}

function AffiliatePage() {
  const { data: me } = useMe();
  const signedIn = Boolean(me?.authenticated);
  const offer = useFetch("/api/affiliate/offer/");
  const [sessionCount, setSessionCount] = useState(20);
  const [quote, setQuote] = useState(null);
  const [quoteError, setQuoteError] = useState("");
  const rules = offer.data;
  const accountHref = !signedIn
    ? "/accounts/login/?next=/profile/affiliate/"
    : me.is_therapist ? "/therapist/affiliate/" : "/profile/affiliate/";
  const joinHref = signedIn ? accountHref : "/accounts/register/?next=/profile/affiliate/";
  const [link, setLink] = useState({ loading: false, error: "", data: null });
  useEffect(() => {
    if (!signedIn) return undefined;
    let live = true;
    setLink({ loading: true, error: "", data: null });
    api("/api/affiliate/")
      .then((data) => { if (live) setLink({ loading: false, error: "", data }); })
      .catch((error) => { if (live) setLink({ loading: false, error: error.message, data: null }); });
    return () => { live = false; };
  }, [signedIn]);
  const percentLabel = rules ? new Intl.NumberFormat("fa-IR").format(Number(rules.percent)) : "";

  useEffect(() => {
    if (!rules) return undefined;
    const controller = new AbortController();
    const params = new URLSearchParams({ successful_sessions: String(sessionCount) });
    fetch(`/api/affiliate/offer/?${params}`, { signal: controller.signal, headers: { Accept: "application/json" } })
      .then((response) => response.json())
      .then((data) => {
        if (!data.ok) {
          setQuote(null);
          setQuoteError(data.message || "محاسبه انجام نشد.");
          return;
        }
        setQuoteError("");
        setQuote(data);
      })
      .catch((error) => {
        if (error.name !== "AbortError") setQuoteError("محاسبه انجام نشد.");
      });
    return () => controller.abort();
  }, [rules, sessionCount]);

  const faqs = [
    {
      question: "پورسانت هر جلسه چقدر است؟",
      answer: rules
        ? `برای هر جلسه واجد شرایط، ${percentLabel} درصد مبلغ جلسه تا سقف ${formatOfferMoney(rules.max_commission_usd, "USD")} به شما تعلق می‌گیرد.`
        : "مبلغ پورسانت را تا بارگذاری تنظیم سیستم نمی‌توانیم نشان دهیم.",
    },
    {
      question: "آیا فقط برای جلسه اول پاداش دریافت می‌کنم؟",
      answer: "خیر. برای تمام جلسات واجد شرایط افرادی که از طریق لینک شما ثبت‌نام کرده‌اند پاداش دریافت می‌کنید.",
    },
    {
      question: "چه زمانی پاداش ثبت می‌شود؟",
      answer: "پس از تکمیل جلسه و تأیید پرداخت موفق، پاداش طبق قوانین سیستم ثبت می‌شود.",
    },
    {
      question: "آیا محدودیتی برای معرفی افراد وجود دارد؟",
      answer: "خیر. محدودیتی برای تعداد افراد معرفی‌شده وجود ندارد.",
    },
    {
      question: "چطور درآمد خود را مشاهده کنم؟",
      answer: "بعد از ورود، لینک اختصاصی و وضعیت پاداش‌ها در حساب همکاری دیده می‌شود.",
    },
    {
      question: "اگر جلسه لغو شود چه اتفاقی می‌افتد؟",
      answer: "جلسات لغوشده یا پرداخت‌نشده مشمول پورسانت نمی‌شوند. در صورت بازگشت وجه، پاداش مطابق قوانین سیستم اصلاح می‌شود.",
    },
  ];

  return (
    <>
      <section className="hero affiliate-hero">
        <div className="landing-wrap affiliate-hero__grid">
          <div>
            <p className="eyebrow">همکاری در معرفی</p>
            <h1>آوینا را معرفی کنید، درآمد مستمر داشته باشید</h1>
            <p className="hero__lead">با معرفی آوینا به دیگران، از هر جلسه واجد شرایط آن‌ها سهم دریافت کنید.</p>
            <Alert>{offer.error}</Alert>
            {offer.loading ? <p className="muted">در حال خواندن تنظیم همکاری…</p> : null}
            {rules ? (
              <div className="affiliate-highlights">
                <p><strong>{percentLabel}٪ پورسانت از هر جلسه</strong></p>
                <p>تا سقف معادل <MoneyFigure>{formatOfferMoney(rules.max_commission_usd, "USD")}</MoneyFigure> برای هر جلسه</p>
                {rules.enabled ? null : <p>ثبت پاداش جدید فعلاً خاموش است.</p>}
              </div>
            ) : null}
            <div className="hero__actions">
              <a className="primary-button" href={joinHref}>{signedIn ? "دیدن لینک اختصاصی" : "ثبت‌نام و دریافت لینک اختصاصی"}</a>
              {signedIn ? null : <a className="secondary-button" href="/accounts/login/?next=/profile/affiliate/">ورود</a>}
            </div>
          </div>
          <form className="affiliate-calc__card" onSubmit={(event) => event.preventDefault()}>
            <h2>درآمد خود را محاسبه کنید</h2>
            <label>تعداد جلسه‌های موفق
              <input type="range" min="1" max="100" value={sessionCount} onChange={(event) => setSessionCount(Number(event.target.value))} />
              <input className="ltr" inputMode="numeric" min="1" max="100" value={sessionCount} onChange={(event) => setSessionCount(Math.min(100, Math.max(1, Number(event.target.value) || 1)))} />
            </label>
            <Alert>{quoteError}</Alert>
            {quote ? (
              <dl>
                <div><dt>جلسه‌های موفق</dt><dd>{new Intl.NumberFormat("fa-IR").format(quote.successful_sessions)}</dd></div>
                <div><dt>درآمد</dt><dd><MoneyFigure>{formatOfferMoney(quote.earnings, "USD")}</MoneyFigure></dd></div>
              </dl>
            ) : null}
            <p className="stat-note">این محاسبه صرفاً تخمینی است و درآمد نهایی به تعداد جلسات تکمیل‌شده، پرداخت‌های موفق و شرایط همکاری بستگی دارد.</p>
          </form>
        </div>
      </section>

      <section className="landing-section">
        <div className="landing-wrap">
          <p className="eyebrow">سه قدم</p>
          <h2>چطور درآمد کسب کنیم؟</h2>
          <ol className="affiliate-steps">
            <li><span>۱</span><Icon name="person_add" /><h3>ثبت‌نام</h3><p>در آوینا ثبت‌نام کنید و لینک معرفی اختصاصی خود را دریافت کنید.</p></li>
            <li><span>۲</span><Icon name="share" /><h3>معرفی دوستان</h3><p>لینک اختصاصی خود را با دیگران به اشتراک بگذارید.</p></li>
            <li><span>۳</span><Icon name="savings" /><h3>کسب درآمد</h3><p>از هر جلسه تکمیل‌شده و پرداخت‌شده افراد معرفی‌شده، پاداش دریافت کنید.</p></li>
          </ol>
        </div>
      </section>

      <section className="landing-section landing-section--soft">
        <div className="landing-wrap">
          <p className="eyebrow">دلیل همکاری</p>
          <h2>چرا همکاری با آوینا؟</h2>
          <div className="affiliate-benefits">
            <article><Icon name="autorenew" /><h3>درآمد تکرارشونده</h3><p>به‌جای دریافت پاداش فقط برای جلسه اول، از هر جلسه واجد شرایط سهم دریافت کنید.</p></article>
            <article><Icon name="all_inclusive" /><h3>معرفی نامحدود</h3><p>بدون محدودیت در تعداد افرادی که به آوینا معرفی می‌کنید.</p></article>
            <article><Icon name="lock" /><h3>حفظ حریم خصوصی</h3><p>اطلاعات درمانی و جزئیات جلسات کاربران کاملاً محرمانه باقی می‌ماند.</p></article>
            <article><Icon name="monitoring" /><h3>گزارش شفاف درآمد</h3><p>پاداش‌های ثبت‌شده و وضعیت درآمد خود را در همین صفحه، بعد از ورود، مشاهده کنید.</p></article>
          </div>
        </div>
      </section>

      <section className="landing-section">
        <div className="landing-wrap">
          <div className="faq-layout">
            <div>
              <p className="eyebrow">پرسش‌ها</p>
              <h2>سوالات متداول</h2>
            </div>
            <div className="faq-list">
              {faqs.map((item) => (
                <details className="faq-item" key={item.question}>
                  <summary>{item.question}</summary>
                  <p>{item.answer}</p>
                </details>
              ))}
            </div>
          </div>
        </div>
      </section>

      <section className="landing-section" id="referral-link">
        <div className="landing-wrap">
          {signedIn ? (
            <>
              <AffiliateShareBox data={link.data} loading={link.loading} error={link.error} titleTag="h2" />
              <a className="secondary-button" href={accountHref}>دیدن گزارش در حساب همکاری</a>
            </>
          ) : (
            <div className="affiliate-link">
              <h2>لینک اختصاصی معرفی شما</h2>
              <p>بعد از ورود، کد و آدرس معرفی با دکمه‌های کپی در حساب همکاری دیده می‌شود.</p>
              <a className="primary-button" href={accountHref}>ورود به حساب همکاری</a>
            </div>
          )}
        </div>
      </section>

      <section className="affiliate-final">
        <div className="landing-wrap">
          <h2>آماده شروع همکاری هستید؟</h2>
          <p>همین امروز لینک اختصاصی معرفی خود را دریافت کنید و از معرفی آوینا درآمد داشته باشید.</p>
          <a className="primary-button" href={joinHref}>شروع همکاری با آوینا</a>
        </div>
      </section>
    </>
  );
}

function App() {
  const path = usePath();
  const [pathname, search] = [path.split("?")[0], path.includes("?") ? path.slice(path.indexOf("?")) : ""];
  const route = pathname.endsWith("/") ? pathname : `${pathname}/`;
  useEffect(() => {
    const titles = {
      "/": "آوینا | درمانگر مناسب خود را پیدا کنید",
      "/affiliate/": "همکاری در معرفی | آوینا",
      "/profile/": "پروفایل مراجع | آوینا",
      "/profile/affiliate/": "همکاری در معرفی | آوینا",
      "/therapist/affiliate/": "همکاری در معرفی | آوینا",
      "/profile/wallet/": "کیف پول | آوینا",
      "/profile/payments/": "کیف پول | آوینا",
      "/profile/bank/": "حساب کاربری | آوینا",
      "/therapist/wallet/": "کیف پول درمانگر | آوینا",
      "/therapist/bank/": "حساب کاربری | آوینا",
      "/therapist/income/": "کیف پول درمانگر | آوینا",
      "/therapist/home/": "امروز | آوینا",
    };
    document.title = titles[route] || "آوینا";
  }, [route]);
  let match;
  let page = <p className="empty-state">این صفحه پیدا نشد.</p>;
  if (route === "/") page = <Home />;
  else if (route === "/therapists/") page = <TherapistList />;
  else if ((match = route.match(/^\/therapists\/([^/]+)\/book\/(\d+)\/$/))) page = <Book slug={match[1]} slotId={match[2]} />;
  else if ((match = route.match(/^\/therapists\/([^/]+)\/$/)) && match[1] !== "photo") page = <TherapistDetail slug={decodeURIComponent(match[1])} />;
  else if (route === "/accounts/login/") page = <Login />;
  else if (route === "/accounts/register/") page = <Register />;
  else if (route === "/affiliate/") page = <AffiliatePage />;
  else if (route === "/therapist/") page = <TherapistLanding />;
  else if (route === "/therapist/register/") page = <TherapistRegister />;
  else if (route === "/profile/") page = <ClientOverview />;
  else if (route === "/profile/account/") page = <ClientAccount tab="info" />;
  else if (route === "/profile/sessions/") page = <ClientSessions key={search} />;
  else if (route === "/profile/payments/") page = <WalletPage role="client" />;
  else if (route === "/profile/affiliate/" || route === "/therapist/affiliate/") page = <ClientAffiliate key={search} />;
  else if (route === "/profile/wallet/") page = <WalletPage role="client" />;
  else if (route === "/profile/bank/") page = <ClientAccount tab="bank" />;
  else if (route === "/therapist/wallet/") page = <WalletPage role="therapist" />;
  else if (route === "/therapist/bank/") page = <TherapistProfile tab="bank" />;
  else if (route === "/profile/notifications/") page = <Notes path="/api/client/notifications/" section="notifications" shell={ClientShell} />;
  else if (route === "/therapist/home/") page = <TherapistToday />;
  else if (route === "/therapist/notifications/") page = <Notes path="/api/therapist/notifications/" section="notifications" shell={TherapistShell} />;
  else if (route === "/therapist/students/") page = <TherapistStudents />;
  else if (route === "/therapist/students/add/") page = <AddStudent />;
  else if ((match = route.match(/^\/therapist\/students\/(\d+)\/$/))) page = <Crm userId={match[1]} />;
  else if (route === "/therapist/caseload/") page = <Caseload key={search} />;
  else if (route === "/therapist/tasks/") page = <Tasks />;
  else if (route === "/therapist/income/") page = <WalletPage role="therapist" />;
  else if (route === "/therapist/profile/") page = <TherapistProfile tab="info" />;
  else if (route === "/therapist/hours/") page = <Hours />;
  else if (route === "/therapist/sessions/") page = <TherapistSessions />;
  return <MeProvider>{page}<ToastStack /></MeProvider>;
}

const mount = document.getElementById("app");
if (mount) createRoot(mount).render(<App />);
