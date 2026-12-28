/** The fine interlaced lines printed on immigration papers, drawn from two sine waves. */
const WIDTH = 340;
const HEIGHT = 150;
const LINES = 26;

function line(n: number): string {
  const phase = (n / LINES) * Math.PI * 2;
  let path = "";
  for (let x = 0; x <= WIDTH; x += 4) {
    const t = (x / WIDTH) * Math.PI * 2;
    const y = HEIGHT / 2 + Math.sin(t * 1.5 + phase) * 44 + Math.sin(t * 4 - phase * 2) * 20;
    path += `${x ? "L" : "M"}${x} ${y.toFixed(1)}`;
  }
  return path;
}

const PATHS = Array.from({ length: LINES }, (_, n) => line(n));

export default function Guilloche() {
  return (
    <svg className="guilloche" viewBox={`0 0 ${WIDTH} ${HEIGHT}`} preserveAspectRatio="none" aria-hidden="true">
      {PATHS.map((d, n) => <path key={n} d={d} />)}
    </svg>
  );
}
