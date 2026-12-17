"use client";

import Card from "@/components/Card";
import Link from "@/components/Link";

export default function ExportPage() {
  return (
    <div className="flex flex-col gap-4">
      <p className="text-sm">
        Choose the export format that best fits your workflow.
      </p>
      <div>
        <div className="grid grid-cols-1 gap-4 md:grid-cols-2 lg:grid-cols-3">
          <Card className="justify-between bg-base-100 p-5">
            <h2 className="text-lg font-bold text-heading">Passes</h2>
            <p className="text-sm">
              Export passes, i.e., if the number of events exceeds a threshold
              per defined time.
            </p>
            <Link
              mode="text"
              href="/export/passes/"
              className="self-start px-0! text-sm font-medium text-link underline underline-offset-2"
            >
              Export Passes
            </Link>
          </Card>
          <Card className="justify-between bg-base-100 p-5">
            <h2 className="text-lg font-bold text-heading">Events per Time</h2>
            <p className="text-sm">
              Export event per configurable time periods. Count events per
              species within hourly, daily, or custom time intervals.
            </p>
            <Link
              mode="text"
              href="/export/time/"
              className="self-start px-0! text-sm font-medium text-link underline underline-offset-2"
            >
              Export Events/Time
            </Link>
          </Card>
          <Card className="justify-between bg-base-100 p-5">
            <h2 className="text-lg font-bold text-heading">Statistics</h2>
            <p className="text-sm">
              Export recording-level statistics such as number of recordings per
              tag and total audio duration.
            </p>
            <Link
              mode="text"
              href="/export/stats/"
              className="self-start px-0! text-sm font-medium text-link underline underline-offset-2"
            >
              Export Statistics
            </Link>
          </Card>
          <Card className="justify-between bg-base-100 p-5">
            <h2 className="text-lg font-bold text-heading">Corrections</h2>
            <p className="text-sm">
              Export how reviewers changed the detector predictions (BirdEdge,
              YOLOBat, AnuraVox) in completed or verified tasks, from the edit
              history or the GUANO detection files.
            </p>
            <Link
              mode="text"
              href="/export/corrections/"
              className="self-start px-0! text-sm font-medium text-link underline underline-offset-2"
            >
              Export Corrections
            </Link>
          </Card>
          <Card className="justify-between bg-base-100 p-5">
            <h2 className="text-lg font-bold text-heading">Yearly Activity</h2>
            <p className="text-sm">
              Export yearly activity heatmaps showing event distribution by hour
              of day vs day of year. Visualize temporal patterns with
              color-coded intensity maps.
            </p>
            <Link
              mode="text"
              href="/export/yearly-activity/"
              className="self-start px-0! text-sm font-medium text-link underline underline-offset-2"
            >
              Export Yearly Activity
            </Link>
          </Card>
          <Card className="justify-between bg-base-100 p-5">
            <h2 className="text-lg font-bold text-heading">ProBat</h2>
            <p className="text-sm">
              Export recording-level species summaries as a ProBat-compatible
              CSV (confidence, call counts, and task notes).
            </p>
            <Link
              mode="text"
              href="/export/probat/"
              className="self-start px-0! text-sm font-medium text-link underline underline-offset-2"
            >
              Export ProBat
            </Link>
          </Card>
          <Card className="justify-between bg-base-100 p-5">
            <h2 className="text-lg font-bold text-heading">MultiBase</h2>
            <p className="text-sm">
              Export your annotation data in MultiBase format, optimized for
              biodiversity databases and species occurrence records.
            </p>
            <Link
              mode="text"
              href="/export/multibase/"
              className="self-start px-0! text-sm font-medium text-link underline underline-offset-2"
            >
              Export MultiBase
            </Link>
          </Card>
          <Card className="justify-between bg-base-100 p-5">
            <h2 className="text-lg font-bold text-heading">Dump</h2>
            <p className="text-sm">
              Export comprehensive sound event annotation data in CSV format
              with all features, coordinates, and metadata..
            </p>
            <Link
              mode="text"
              href="/export/dump/"
              className="self-start px-0! text-sm font-medium text-link underline underline-offset-2"
            >
              Export Dump
            </Link>
          </Card>
        </div>
      </div>
    </div>
  );
}
