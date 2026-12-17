import Header from "@/components/Header";
import { H1 } from "@/components/Headings";
import type { Crumb } from "@/components/navigation/Breadcrumbs";

/** A page with a title only. The breadcrumbs default to the title itself. */
export default function Hero({ text, crumbs }: { text: string; crumbs?: Crumb[] }) {
  return (
    <Header crumbs={crumbs ?? [{ label: text }]}>
      <H1>{text}</H1>
    </Header>
  );
}
