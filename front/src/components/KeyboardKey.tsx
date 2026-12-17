export default function KeyboardKey({ code }: { code: string }) {
  return (
    <span className="inline-block px-1 font-mono bg-ink-900 border-ink-800 border rounded text-ink-300 text-xs">
      {code}
    </span>
  );
}
