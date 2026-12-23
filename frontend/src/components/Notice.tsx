export default function Notice({
  children,
  tone = "error",
}: {
  children: React.ReactNode;
  tone?: "error" | "success" | "info";
}) {
  const colors = {
    error: "border-red-200 bg-red-50 text-red-800",
    success: "border-green-200 bg-green-50 text-green-800",
    info: "border-ink/10 bg-white text-ink-soft",
  };
  return (
    <div className={`mb-4 rounded border px-3 py-2 text-sm ${colors[tone]}`} role="status">
      {children}
    </div>
  );
}
