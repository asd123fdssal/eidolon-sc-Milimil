// Japan's holidays as the backend lists them (.scratch/calendar spec「节假日」), a year at a time.
// A year read is kept for as long as the page is open, so the play page and the calendar read each
// year once; one that failed is read again next time.

import { api, json } from "@/lib/api";
import type { Holiday } from "@/lib/calendar";

const read = new Map<number, Promise<Holiday[]>>();

// The calendar API returns the Japanese names, including historical one-off holidays.
const koreanNames: Record<string, string> = {
  元日: "새해 첫날", 成人の日: "성년의 날", 建国記念の日: "건국기념일",
  天皇誕生日: "일왕 탄생일", 春分の日: "춘분의 날", 昭和の日: "쇼와의 날",
  憲法記念日: "헌법기념일", みどりの日: "녹색의 날", こどもの日: "어린이날",
  海の日: "바다의 날", 山の日: "산의 날", 敬老の日: "경로의 날",
  秋分の日: "추분의 날", 体育の日: "체육의 날", スポーツの日: "스포츠의 날",
  文化の日: "문화의 날", 勤労感謝の日: "근로감사의 날", 振替休日: "대체휴일",
  国民の休日: "국민의 휴일", 大喪の礼: "일왕 국장일", 結婚の儀: "왕실 혼례일",
  天皇の即位の日: "일왕 즉위일", 即位礼正殿の儀: "일왕 즉위식",
  即位礼正殿の儀が行われる日: "일왕 즉위식",
};

/** The holidays of `year`, by date; none for a year the backend cannot work out. */
export function getHolidays(year: number): Promise<Holiday[]> {
  let holidays = read.get(year);
  if (!holidays) {
    holidays = api(`/api/calendar/holidays?${new URLSearchParams({ year: String(year) })}`)
      .then((res) => json<Holiday[]>(res))
      .then((days) => days.map(({ date, name }) => ({ date, name: koreanNames[name] ?? name })));
    holidays.catch(() => read.delete(year));
    read.set(year, holidays);
  }
  return holidays;
}
