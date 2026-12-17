"use client";
import { Transition } from "@headlessui/react";
import { ToastIcon, Toaster, resolveValue } from "react-hot-toast";

export default function Notification() {
  return (
    <Toaster position="top-right">
      {(t) => (
        <Transition
          as="div"
          appear
          show={t.visible}
          enter="transition-all duration-150"
          enterFrom="opacity-0 scale-50"
          enterTo="opacity-100 scale-100"
          leave="transition-all duration-150"
          leaveFrom="opacity-100 scale-100"
          leaveTo="opacity-0 scale-75"
        >
          <ToastIcon toast={t} />
          <div className="pl-4 text-sm font-normal transform p-4 flex rounded items-center divide-x divide-ink-300 space-x-4 space-x border dark:divide-ink-500 shadow-lg bg-ink-50 border-ink-200 dark:bg-ink-700 dark:border-ink-800">
            <p className="px-2">{resolveValue(t.message, t)}</p>
          </div>
        </Transition>
      )}
    </Toaster>
  );
}
