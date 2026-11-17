import * as React from "react";

const BUBBLE = "M12.04 2C6.58 2 2.13 6.45 2.13 11.91c0 1.75.46 3.45 1.32 4.95L2.05 22l5.25-1.38a9.9 9.9 0 0 0 4.74 1.21h.01c5.46 0 9.91-4.45 9.91-9.91 0-2.65-1.03-5.14-2.9-7.01A9.84 9.84 0 0 0 12.04 2z";
const PHONE = "M17.47 14.38c-.3-.15-1.76-.87-2.03-.97-.27-.1-.47-.15-.67.15-.2.3-.77.97-.94 1.17-.17.2-.35.22-.65.07-.3-.15-1.26-.46-2.4-1.48-.89-.79-1.49-1.77-1.66-2.07-.17-.3-.02-.46.13-.61.14-.13.3-.35.45-.52.15-.17.2-.3.3-.5.1-.2.05-.37-.02-.52-.08-.15-.67-1.62-.92-2.22-.24-.58-.49-.5-.67-.51h-.57c-.2 0-.52.07-.8.37-.27.3-1.04 1.02-1.04 2.48 0 1.46 1.07 2.88 1.21 3.08.15.2 2.1 3.2 5.08 4.49.71.31 1.26.49 1.69.63.71.23 1.36.2 1.87.12.57-.09 1.76-.72 2.01-1.41.25-.69.25-1.29.17-1.41-.07-.12-.27-.2-.57-.35z";

/**
 * The WhatsApp logo (speech bubble with a phone). By default it is the brand
 * green with a white phone. With `mono` it is one colour (the text colour of
 * its parent) with the phone cut out, so it can sit on a green button (white)
 * or on a plain background (green) in every appearance.
 */
export function WhatsAppIcon({ className, mono }: { className?: string; mono?: boolean }) {
  const id = React.useId();
  if (mono)
    return (
      <svg viewBox="0 0 24 24" className={className} aria-hidden>
        <mask id={id} maskUnits="userSpaceOnUse" x="0" y="0" width="24" height="24">
          <path fill="#fff" d={BUBBLE} />
          <path fill="#000" d={PHONE} />
        </mask>
        <rect width="24" height="24" fill="currentColor" mask={`url(#${id})`} />
      </svg>
    );
  return (
    <svg viewBox="0 0 24 24" className={className} aria-hidden>
      <path fill="#25D366" d={BUBBLE} />
      <path fill="#fff" d={PHONE} />
    </svg>
  );
}
