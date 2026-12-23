// Drapeau de la République tunisienne (proportions officielles 2:3).
export default function Flag({ width = 36, className = "" }) {
  return (
    <svg
      className={className}
      width={width}
      height={(width * 2) / 3}
      viewBox="-60 -40 120 80"
      role="img"
      aria-label="Drapeau de la Tunisie"
    >
      <path fill="#e70013" d="M-60-40H60v80H-60z" />
      <circle fill="#fff" r="20" />
      <circle fill="#e70013" r="15" />
      <circle fill="#fff" cx="4" r="12" />
      <path fill="#e70013" d="M-5 0l16.281-5.29L1.22 8.56V-8.56L11.28 5.29z" />
    </svg>
  );
}
