import Card from "@/components/Card";
import { H3 } from "@/components/Headings";
import { InputGroup } from "@/components/inputs/index";

interface ExportDateRangeFilterProps {
  startDate: Date | null;
  endDate: Date | null;
  onStartDateChange: (date: Date | null) => void;
  onEndDateChange: (date: Date | null) => void;
}

export default function ExportDateRangeFilter({
  startDate,
  endDate,
  onStartDateChange,
  onEndDateChange,
}: ExportDateRangeFilterProps) {
  return (
    <Card>
      <div>
        <H3 className="text-lg">Date Range Filter</H3>
        <p className="text-ink-500">
          Optionally filter recordings to a specific date range.
        </p>
      </div>
      <div className="space-y-4">
        <InputGroup name="start-date" label="Start Date (Optional)">
          <input
            type="date"
            value={startDate ? startDate.toISOString().split('T')[0] : ''}
            onChange={(e) => onStartDateChange(e.target.valueAsDate)}
            className="w-full px-3 py-2 border border-ink-300 rounded-md focus:outline-none focus:ring-2 focus:ring-brand-500 focus:border-brand-500 dark:border-ink-600 dark:bg-ink-700 dark:text-ink-100"
          />
        </InputGroup>

        <InputGroup name="end-date" label="End Date (Optional)">
          <input
            type="date"
            value={endDate ? endDate.toISOString().split('T')[0] : ''}
            onChange={(e) => onEndDateChange(e.target.valueAsDate)}
            className="w-full px-3 py-2 border border-ink-300 rounded-md focus:outline-none focus:ring-2 focus:ring-brand-500 focus:border-brand-500 dark:border-ink-600 dark:bg-ink-700 dark:text-ink-100"
          />
        </InputGroup>

        {(startDate || endDate) && (
          <div className="bg-ink-100 dark:bg-ink-800 rounded-lg p-3">
            <p className="text-sm text-ink-600 dark:text-ink-400">
              <strong>Date Filter:</strong>
              {startDate && endDate
                ? ` ${startDate.toLocaleDateString()} to ${endDate.toLocaleDateString()}`
                : startDate
                  ? ` From ${startDate.toLocaleDateString()}`
                  : ` Until ${endDate?.toLocaleDateString()}`
              }
            </p>
          </div>
        )}
      </div>
    </Card>
  );
}
