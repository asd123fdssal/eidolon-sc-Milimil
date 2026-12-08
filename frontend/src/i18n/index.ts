import type { zh } from "./zh";
import { ko } from "./ko";

export type Messages = typeof zh;
export const copy: Messages = ko;
