export default function SourceDate({ date }: { date?: string | null }) {
  return date ? <>Source date: <time dateTime={date}>{date}</time></> : <>Date unknown</>;
}
