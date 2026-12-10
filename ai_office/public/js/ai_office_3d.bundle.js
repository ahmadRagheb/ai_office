import { DEFAULT_LAYOUT, FURNITURE_TYPES, OfficeScene, ROOM_KINDS } from "./office/scene.js";

frappe.provide("ai_office");
ai_office.OfficeScene = OfficeScene;
ai_office.office = { DEFAULT_LAYOUT, FURNITURE_TYPES, ROOM_KINDS };
