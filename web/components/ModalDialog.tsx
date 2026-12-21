"use client";

import {
  useEffect,
  type ComponentPropsWithoutRef,
  type RefObject,
} from "react";

import styles from "./ModalDialog.module.css";

type ModalDialogProps = ComponentPropsWithoutRef<"dialog"> & {
  dialogRef: RefObject<HTMLDialogElement | null>;
  variant?: "standard" | "wide" | "sheet" | "fullscreen";
  active?: boolean;
  closeOnBackdrop?: boolean;
};

export function ModalDialog({
  dialogRef,
  className,
  variant = "standard",
  active = true,
  closeOnBackdrop = false,
  onClick,
  ...props
}: ModalDialogProps) {
  useEffect(() => {
    const dialog = dialogRef.current;
    if (active && dialog && !dialog.open) dialog.showModal();
  }, [active, dialogRef]);

  return (
    <dialog
      {...props}
      ref={dialogRef}
      className={[
        variant !== "fullscreen" && styles.frame,
        (variant === "wide" || variant === "sheet") && styles[variant],
        className,
      ]
        .filter(Boolean)
        .join(" ")}
      onClick={(event) => {
        onClick?.(event);
        if (
          closeOnBackdrop &&
          !event.defaultPrevented &&
          event.target === event.currentTarget
        )
          event.currentTarget.close();
      }}
    />
  );
}
