"use client"

import { Toaster as Sonner, toast, type ToasterProps } from "sonner"
import { X } from "lucide-react"
import { cn } from "../../lib/utils"
import { Spinner } from "./spinner.js"

const dots = {
  success: "bg-(--toast-dot-success) ring-(--toast-dot-success)/15",
  info: "bg-(--toast-dot-info) ring-(--toast-dot-info)/15",
  warning: "bg-(--toast-dot-warning) ring-(--toast-dot-warning)/15",
  error: "bg-(--toast-dot-error) ring-(--toast-dot-error)/15",
}

function Dot({ tone }: { tone: keyof typeof dots }) {
  return <span data-slot="toast-dot" className={cn("block size-[7px] rounded-full ring-3", dots[tone])} />
}

const footerButton =
  "min-w-[40%] flex-1 basis-0 truncate border-t border-toast-divider px-2 py-[9px] text-xs font-medium outline-none transition-colors duration-(--duration-feedback) hover:bg-toast-control-hover focus-visible:shadow-[inset_0_0_0_2px_var(--toast-ring)]"

/** Mount once near the root of the app, then call `toast.success("Saved")` from anywhere. */
function Toaster({ className, toastOptions, icons, closeButton = true, position = "bottom-right", ...props }: ToasterProps) {
  return (
    <Sonner
      className={className}
      position={position}
      closeButton={closeButton}
      icons={{
        success: <Dot tone="success" />,
        info: <Dot tone="info" />,
        warning: <Dot tone="warning" />,
        error: <Dot tone="error" />,
        loading: <Spinner aria-hidden="true" className="size-3.5 text-toast-muted-foreground" />,
        close: <X aria-hidden="true" className="size-3.5" />,
        ...icons,
      }}
      toastOptions={{
        unstyled: true,
        ...toastOptions,
        classNames: {
          toast: "flex w-(--width) flex-wrap overflow-hidden rounded-2xl bg-toast font-sans text-toast-foreground shadow-toast backdrop-blur-(--toast-blur) backdrop-saturate-[1.45] focus-visible:shadow-[var(--elevation-toast),0_0_0_2px_var(--focus-color)]! [&[data-expanded=false][data-front=false]>*]:opacity-0",
          icon: "relative flex h-[43px] w-[31px] shrink-0 items-center pl-3.5",
          loader: "left-[17.5px]!",
          content: "flex min-w-[calc(100%-31px)] flex-1 flex-col gap-0.5 py-3 pr-10.5 pl-3.5 [[data-icon]+&]:pl-0",
          title: "text-xm font-medium text-pretty text-toast-foreground",
          description: "text-xs text-pretty text-toast-muted-foreground",
          closeButton: "absolute top-[11px] right-[11px] z-1 flex size-5.5 items-center justify-center rounded-[7px] text-toast-muted-foreground outline-none transition-colors duration-(--duration-feedback) after:absolute after:-inset-1 hover:bg-toast-control-hover hover:text-toast-foreground focus-visible:ring-2 focus-visible:ring-(--toast-ring)",
          actionButton: cn(footerButton, "text-toast-foreground"),
          cancelButton: cn(footerButton, "border-r font-normal text-toast-muted-foreground hover:text-toast-foreground"),
          ...toastOptions?.classNames,
        },
      }}
      {...props}
    />
  )
}

export { Toaster, toast, type ToasterProps }
