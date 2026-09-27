export function formatApiErrorDetail(detail) {
  if (detail == null) return "Something went wrong. Please try again.";
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail))
    return detail
      .map((e) => (e && typeof e.msg === "string" ? e.msg : JSON.stringify(e)))
      .filter(Boolean)
      .join(" ");
  if (detail && typeof detail.msg === "string") return detail.msg;
  return String(detail);
}

export function formatApiError(err, fallback = "Request failed. Please try again.") {
  if (!err) return fallback;
  const detail = err?.response?.data?.detail;
  const message = err?.response?.data?.message;
  if (detail) return formatApiErrorDetail(detail);
  if (message) return String(message);
  if (err.message) return err.message;
  return fallback;
}
