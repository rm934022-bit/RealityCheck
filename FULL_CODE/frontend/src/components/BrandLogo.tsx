interface BrandLogoProps {
  className?: string;
  strokeWidth?: number;
}

/** Custom geometric shield-and-checkmark symbol shared across navigation, assistant avatar, and favicon. */
export function BrandLogo({ className = "h-4 w-4", strokeWidth = 2 }: BrandLogoProps) {
  return (
    <svg
      xmlns="http://www.w3.org/2000/svg"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth={strokeWidth}
      strokeLinecap="round"
      strokeLinejoin="round"
      className={className}
      aria-hidden="true"
    >
      <path d="M12 2.5L4.5 5.3V11.4C4.5 16.4 7.7 19.9 12 21.5C16.3 19.9 19.5 16.4 19.5 11.4V5.3L12 2.5Z" />
      <path d="M8.6 12.1L11.0 14.5L15.6 9.5" />
    </svg>
  );
}
