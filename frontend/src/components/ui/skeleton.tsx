import type { ComponentProps } from "react";
// Adapted from the shadcn/ui New York skeleton for the workspace theme.
export function Skeleton({ className = "", ...props }: ComponentProps<"div">) {
  return (
    <div
      data-slot="skeleton"
      className={`my-4 h-4 animate-pulse rounded-md bg-[var(--wash)] motion-reduce:animate-none ${className}`}
      {...props}
    />
  );
}
