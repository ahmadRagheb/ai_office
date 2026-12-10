// The AI Office 3D scene: a furnished office drawn from a saved layout, with people who walk, sit and work.
// Everything is built from simple shapes and canvas textures: no external model or image files.
import * as THREE from "three";
import { OrbitControls } from "three/examples/jsm/controls/OrbitControls.js";
import { CSS2DObject, CSS2DRenderer } from "three/examples/jsm/renderers/CSS2DRenderer.js";
import { RoundedBoxGeometry } from "three/examples/jsm/geometries/RoundedBoxGeometry.js";

const WALK_SPEED = 3.2; // units per second
const DOOR_WIDTH = 1.7;
const WALL_HEIGHT = 2.6;
const DESK_GAP_X = 3.4;
const DESK_GAP_Z = 3.6;

export const FURNITURE_TYPES = [
	{ type: "desk", label: "Desk" },
	{ type: "plant", label: "Plant" },
	{ type: "sofa", label: "Sofa" },
	{ type: "armchair", label: "Armchair" },
	{ type: "bookshelf", label: "Bookshelf" },
	{ type: "coffee_bar", label: "Coffee bar" },
	{ type: "round_table", label: "Round table" },
	{ type: "rug", label: "Rug" },
	{ type: "lamp", label: "Floor lamp" },
	{ type: "whiteboard", label: "Whiteboard" },
	{ type: "water_cooler", label: "Water cooler" },
	{ type: "printer", label: "Printer" },
];

export const ROOM_KINDS = {
	open: "Open office",
	department: "Department",
	meeting: "Meeting room",
	manager: "Manager's office",
	library: "Library & training",
	lounge: "Lounge",
	rest: "Rest area",
};

export const DEFAULT_LAYOUT = {
	version: 1,
	floor_color: "#d9cbb5",
	wall_color: "#e9e6df",
	lighting: "auto",
	rooms: [
		{ id: "manager", kind: "manager", label: "Manager's office", x: -22, z: -14, w: 9, d: 8, color: "#e6dccb", walls: true, door: "bottom" },
		{ id: "meeting", kind: "meeting", label: "Meeting room", x: -12, z: -14, w: 12, d: 8, color: "#d5e2ee", walls: true, door: "bottom" },
		{ id: "library", kind: "library", label: "Library & training", x: 1, z: -14, w: 10, d: 8, color: "#e3dbeb", walls: false, door: "bottom" },
		{ id: "lounge", kind: "lounge", label: "Lounge", x: 12, z: -14, w: 10, d: 10, color: "#d9e9d6", walls: false, door: "bottom" },
		{ id: "open", kind: "open", label: "Open office", x: -22, z: -5, w: 33, d: 19, color: "#ebe5da", walls: false, door: "bottom" },
		{ id: "rest", kind: "rest", label: "Rest area", x: 12, z: 5, w: 10, d: 9, color: "#dcdfee", walls: true, door: "left" },
	],
	furniture: [
		{ id: "f1", type: "desk", x: -17.5, z: -11.5, rot: 0 },
		{ id: "f2", type: "bookshelf", x: -20.5, z: -13.4, rot: 0 },
		{ id: "f3", type: "plant", x: -13.8, z: -13.2, rot: 0 },
		{ id: "f4", type: "armchair", x: -20.5, z: -8.5, rot: 0.6 },
		{ id: "f5", type: "bookshelf", x: 2.6, z: -13.4, rot: 0 },
		{ id: "f6", type: "bookshelf", x: 4.6, z: -13.4, rot: 0 },
		{ id: "f7", type: "bookshelf", x: 6.6, z: -13.4, rot: 0 },
		{ id: "f8", type: "bookshelf", x: 8.6, z: -13.4, rot: 0 },
		{ id: "f9", type: "rug", x: 6, z: -9.5, rot: 0 },
		{ id: "f10", type: "armchair", x: 3.4, z: -8, rot: 2.6 },
		{ id: "f11", type: "lamp", x: 10.2, z: -7.2, rot: 0 },
		{ id: "f12", type: "coffee_bar", x: 17, z: -13.3, rot: 0 },
		{ id: "f13", type: "sofa", x: 17, z: -6, rot: Math.PI },
		{ id: "f14", type: "round_table", x: 14.6, z: -9.6, rot: 0 },
		{ id: "f15", type: "plant", x: 21.2, z: -13.2, rot: 0 },
		{ id: "f16", type: "water_cooler", x: 21.2, z: -9, rot: -1.57 },
		{ id: "f17", type: "plant", x: -21.2, z: 13.2, rot: 0 },
		{ id: "f18", type: "plant", x: 10.2, z: 13.2, rot: 0 },
		{ id: "f19", type: "printer", x: 10, z: -3.8, rot: -1.57 },
		{ id: "f20", type: "plant", x: 10.2, z: -4.2, rot: 0 },
		{ id: "f21", type: "whiteboard", x: -21.4, z: 1, rot: 1.57 },
	],
};

// ------------------------------------------------------------------ helpers

function hash(str) {
	let h = 2166136261;
	for (let i = 0; i < str.length; i++) {
		h ^= str.charCodeAt(i);
		h = Math.imul(h, 16777619);
	}
	return h >>> 0;
}

function pick(list, n) {
	return list[n % list.length];
}

const SKIN = ["#f1c7a5", "#e0ac69", "#c68642", "#8d5524", "#f5d0b5", "#d9a17c", "#a86b44"];
const HAIR = ["#2b1b10", "#4a2f1b", "#111111", "#7a4b24", "#b07a3a", "#3d3d3d", "#5a3825"];
const PANTS = ["#2e3440", "#3b4252", "#1f2a44", "#4c3b2a", "#2d3b2f", "#444444"];

function snap(v, step) {
	return Math.round(v / step) * step;
}

function canvasTexture(draw, size = 512, repeat = 1) {
	const c = document.createElement("canvas");
	c.width = c.height = size;
	draw(c.getContext("2d"), size);
	const t = new THREE.CanvasTexture(c);
	t.wrapS = t.wrapT = THREE.RepeatWrapping;
	t.repeat.set(repeat, repeat);
	t.colorSpace = THREE.SRGBColorSpace;
	t.anisotropy = 4;
	return t;
}

// Wood planks, drawn in greys so the material colour tints them.
function woodTexture() {
	return canvasTexture((g, s) => {
		g.fillStyle = "#ffffff";
		g.fillRect(0, 0, s, s);
		const rows = 8;
		const h = s / rows;
		for (let r = 0; r < rows; r++) {
			const off = (r % 2) * (s / 3);
			for (let k = -1; k < 3; k++) {
				const x = off + (k * s) / 1.5;
				const shade = 225 + ((r * 37 + k * 53) % 30);
				g.fillStyle = `rgb(${shade},${shade},${shade})`;
				g.fillRect(x, r * h, s / 1.5, h);
				g.strokeStyle = "rgba(0,0,0,0.18)";
				g.lineWidth = 2;
				g.strokeRect(x, r * h, s / 1.5, h);
			}
			for (let i = 0; i < 6; i++) {
				g.strokeStyle = "rgba(0,0,0,0.05)";
				g.beginPath();
				const y = r * h + ((i + 1) * h) / 7;
				g.moveTo(0, y);
				g.bezierCurveTo(s / 3, y + 3, (2 * s) / 3, y - 3, s, y);
				g.stroke();
			}
		}
	});
}

// Carpet tiles: soft noise with a faint grid.
function carpetTexture() {
	return canvasTexture((g, s) => {
		const img = g.createImageData(s, s);
		for (let i = 0; i < s * s; i++) {
			const v = 228 + Math.floor(Math.random() * 27);
			img.data.set([v, v, v, 255], i * 4);
		}
		g.putImageData(img, 0, 0);
		g.strokeStyle = "rgba(0,0,0,0.06)";
		g.lineWidth = 2;
		for (let k = 0; k <= 4; k++) {
			g.beginPath();
			g.moveTo((k * s) / 4, 0);
			g.lineTo((k * s) / 4, s);
			g.moveTo(0, (k * s) / 4);
			g.lineTo(s, (k * s) / 4);
			g.stroke();
		}
	}, 256);
}

function grassTexture() {
	return canvasTexture((g, s) => {
		const img = g.createImageData(s, s);
		for (let i = 0; i < s * s; i++) {
			const v = Math.floor(Math.random() * 22);
			img.data.set([150 + v, 175 + v, 140 + v, 255], i * 4);
		}
		g.putImageData(img, 0, 0);
	}, 256);
}

// ------------------------------------------------------------------- scene

export class OfficeScene {
	constructor(container, opts = {}) {
		this.container = container;
		this.onSelect = opts.onSelect || (() => {});
		this.onDesignSelect = opts.onDesignSelect || (() => {});
		this.onRoomDrawn = opts.onRoomDrawn || (() => {});
		this.characters = new Map();
		this.selected = null;
		this.agents = [];
		this.sleeping = false;
		this.layout = JSON.parse(JSON.stringify(DEFAULT_LAYOUT));
		this.design = false;
		this.designSel = null; // {kind: "furniture"|"room", id}
		this.drawing = false;
		this.view = localStorage.getItem("ai_office_view") === "top" ? "top" : "angled";
		this.clock = new THREE.Clock();
		this.mats = {};
		this._init();
	}

	_init() {
		const { clientWidth: w, clientHeight: h } = this.container;
		this.scene = new THREE.Scene();

		this.camera = new THREE.PerspectiveCamera(40, w / h, 0.1, 400);

		this.renderer = new THREE.WebGLRenderer({ antialias: true });
		this.renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
		this.renderer.setSize(w, h);
		this.renderer.shadowMap.enabled = true;
		this.renderer.shadowMap.type = THREE.PCFSoftShadowMap;
		this.renderer.outputColorSpace = THREE.SRGBColorSpace;
		this.renderer.toneMapping = THREE.ACESFilmicToneMapping;
		this.renderer.toneMappingExposure = 1.05;
		this.container.appendChild(this.renderer.domElement);

		this.labels = new CSS2DRenderer();
		this.labels.setSize(w, h);
		Object.assign(this.labels.domElement.style, { position: "absolute", top: "0", left: "0", pointerEvents: "none" });
		this.container.appendChild(this.labels.domElement);

		this.controls = new OrbitControls(this.camera, this.renderer.domElement);
		this.controls.enableDamping = true;
		this.controls.minDistance = 8;
		this.controls.maxDistance = 90;
		this.controls.screenSpacePanning = false;

		this.hemi = new THREE.HemisphereLight(0xffffff, 0xb8a88f, 1.4);
		this.scene.add(this.hemi);
		this.sun = new THREE.DirectionalLight(0xfff4e0, 2.2);
		this.sun.castShadow = true;
		this.sun.shadow.mapSize.set(2048, 2048);
		this.sun.shadow.bias = -0.0005;
		this.sun.shadow.normalBias = 0.02;
		this.scene.add(this.sun, this.sun.target);

		this.tex = { wood: woodTexture(), carpet: carpetTexture(), grass: grassTexture() };

		this.world = new THREE.Group(); // floors, walls, rooms, furniture, desks — rebuilt on layout change
		this.scene.add(this.world);
		this.ringObj = this._makeRing();
		this.scene.add(this.ringObj);
		this.designRing = this._makeRing(0xff8a00);
		this.scene.add(this.designRing);

		this._rebuild();
		this.setView(this.view, false);

		this.raycaster = new THREE.Raycaster();
		this.pointer = new THREE.Vector2();
		this.groundPlane = new THREE.Plane(new THREE.Vector3(0, 1, 0), 0);
		const el = this.renderer.domElement;
		el.addEventListener("pointerdown", (e) => this._onPointerDown(e), { capture: true });
		el.addEventListener("pointermove", (e) => this._onPointerMove(e));
		el.addEventListener("pointerup", (e) => this._onPointerUp(e));
		this._onKey = (e) => this._onKeyDown(e);
		window.addEventListener("keydown", this._onKey);

		this.controls.addEventListener("start", () => (this._userMoved = true));
		this._resize = () => this.resize();
		window.addEventListener("resize", this._resize);
		this._observer = new ResizeObserver(() => this.resize());
		this._observer.observe(this.container);
		this.renderer.setAnimationLoop(() => this._tick());
	}

	// ------------------------------------------------------------- materials

	_mat(color, opts = {}) {
		const key = color + JSON.stringify(opts);
		if (!this.mats[key]) this.mats[key] = new THREE.MeshStandardMaterial({ color, roughness: 0.75, ...opts });
		return this.mats[key];
	}

	_mesh(geo, mat, x = 0, y = 0, z = 0, parent) {
		const m = new THREE.Mesh(geo, mat);
		m.position.set(x, y, z);
		m.castShadow = true;
		m.receiveShadow = true;
		(parent || this.world).add(m);
		return m;
	}

	_box(w, h, d, mat, x, y, z, parent, radius = 0) {
		const geo = radius ? new RoundedBoxGeometry(w, h, d, 2, radius) : new THREE.BoxGeometry(w, h, d);
		return this._mesh(geo, typeof mat === "string" || typeof mat === "number" ? this._mat(mat) : mat, x, y, z, parent);
	}

	_cyl(rt, rb, h, mat, x, y, z, parent, seg = 20) {
		return this._mesh(
			new THREE.CylinderGeometry(rt, rb, h, seg),
			typeof mat === "string" || typeof mat === "number" ? this._mat(mat) : mat,
			x,
			y,
			z,
			parent
		);
	}

	_label(text, cls, pos, parent) {
		const div = document.createElement("div");
		div.className = cls;
		div.textContent = text;
		const obj = new CSS2DObject(div);
		obj.position.copy(pos);
		(parent || this.world).add(obj);
		return obj;
	}

	// ---------------------------------------------------------------- layout

	setLayout(layout) {
		this.layout = layout && layout.rooms ? JSON.parse(JSON.stringify(layout)) : JSON.parse(JSON.stringify(DEFAULT_LAYOUT));
		this._rebuild();
		this.setView(this.view, false);
	}

	getLayout() {
		return JSON.parse(JSON.stringify(this.layout));
	}

	_room(kind) {
		return this.layout.rooms.find((r) => r.kind === kind);
	}

	_roomById(id) {
		return this.layout.rooms.find((r) => r.id === id);
	}

	_bounds() {
		const rs = this.layout.rooms;
		if (!rs.length) return { x0: -20, z0: -14, x1: 20, z1: 14 };
		const b = { x0: Infinity, z0: Infinity, x1: -Infinity, z1: -Infinity };
		for (const r of rs) {
			b.x0 = Math.min(b.x0, r.x);
			b.z0 = Math.min(b.z0, r.z);
			b.x1 = Math.max(b.x1, r.x + r.w);
			b.z1 = Math.max(b.z1, r.z + r.d);
		}
		b.x0 -= 1;
		b.z0 -= 1;
		b.x1 += 1;
		b.z1 += 1;
		return b;
	}

	_dispose(obj) {
		obj.traverse((o) => {
			if (o.geometry) o.geometry.dispose();
			if (o.element && o.element.parentNode) o.element.parentNode.removeChild(o.element);
		});
	}

	_rebuild() {
		this._dispose(this.world);
		this.world.clear();
		this.furnitureObjs = new Map();
		this.roomFloors = new Map();
		this.monitors = new Map();
		this.meetingSeats = [];
		this.bedSlots = [];

		const b = this._bounds();
		this.b = b;
		const cx = (b.x0 + b.x1) / 2;
		const cz = (b.z0 + b.z1) / 2;
		this.center = new THREE.Vector3(cx, 0, cz);

		// Sun and shadow camera cover the whole building.
		const span = Math.max(b.x1 - b.x0, b.z1 - b.z0) / 2 + 4;
		this.sun.position.set(cx + 18, 40, cz + 22);
		this.sun.target.position.set(cx, 0, cz);
		Object.assign(this.sun.shadow.camera, { left: -span, right: span, top: span, bottom: -span, near: 1, far: 120 });
		this.sun.shadow.camera.updateProjectionMatrix();

		// Outside: lawn.
		const grass = new THREE.Mesh(
			new THREE.PlaneGeometry(300, 300),
			new THREE.MeshStandardMaterial({ color: "#c9d8bd", map: this.tex.grass, roughness: 1 })
		);
		this.tex.grass.repeat.set(60, 60);
		grass.rotation.x = -Math.PI / 2;
		grass.position.set(cx, -0.06, cz);
		grass.receiveShadow = true;
		this.world.add(grass);

		// Building floor: wood.
		const wood = this.tex.wood.clone();
		wood.needsUpdate = true;
		wood.repeat.set((b.x1 - b.x0) / 6, (b.z1 - b.z0) / 6);
		const floor = new THREE.Mesh(
			new THREE.BoxGeometry(b.x1 - b.x0, 0.1, b.z1 - b.z0),
			new THREE.MeshStandardMaterial({ color: this.layout.floor_color || "#d9cbb5", map: wood, roughness: 0.6 })
		);
		floor.position.set(cx, -0.05, cz);
		floor.receiveShadow = true;
		floor.userData.ground = true;
		this.world.add(floor);
		this.groundMesh = floor;

		this._buildOuterWalls(b);
		for (const r of this.layout.rooms) this._buildRoom(r);
		for (const f of this.layout.furniture) this._addFurnitureObj(f);
		this._buildDesks();
		this._assignTargets();
		this._refreshDesignRing();
		this._applyLighting();
	}

	_buildOuterWalls(b) {
		const wall = this._mat(this.layout.wall_color || "#e9e6df");
		const trim = this._mat("#8f877b");
		this.windowMat = new THREE.MeshStandardMaterial({
			color: "#bfe1f2",
			transparent: true,
			opacity: 0.45,
			emissive: "#9fd3ee",
			emissiveIntensity: 0.25,
			roughness: 0.1,
		});
		const H = 3;
		const T = 0.25;
		const w = b.x1 - b.x0;
		const d = b.z1 - b.z0;
		const cx = (b.x0 + b.x1) / 2;
		const cz = (b.z0 + b.z1) / 2;

		// Back wall (far side) and left wall: full height with a band of windows.
		const windowWall = (len, horizontal, fixed) => {
			const g = new THREE.Group();
			this._box(len, 0.9, T, wall, 0, 0.45, 0, g);
			this._box(len, 0.5, T, wall, 0, H - 0.25, 0, g);
			const pane = new THREE.Mesh(new THREE.BoxGeometry(len, H - 1.4, 0.06), this.windowMat);
			pane.position.y = 0.9 + (H - 1.4) / 2;
			g.add(pane);
			const n = Math.max(2, Math.round(len / 3));
			for (let i = 0; i <= n; i++) this._box(0.12, H - 1.4, T, trim, -len / 2 + (i * len) / n, 0.9 + (H - 1.4) / 2, 0, g);
			this._box(len, 0.06, T + 0.1, trim, 0, 0.9, 0, g);
			if (horizontal) g.position.set(cx, 0, fixed);
			else {
				g.rotation.y = Math.PI / 2;
				g.position.set(fixed, 0, cz);
			}
			this.world.add(g);
		};
		windowWall(w + T, true, b.z0);
		windowWall(d + T, false, b.x0);
		// Near walls stay low so the inside is visible.
		this._box(w + T, 0.35, T, wall, cx, 0.175, b.z1);
		this._box(T, 0.35, d + T, wall, b.x1, 0.175, cz);
	}

	_doorPoints(r) {
		const off = 1.1;
		switch (r.door) {
			case "top":
				return { inside: new THREE.Vector3(r.x + r.w / 2, 0, r.z + off), outside: new THREE.Vector3(r.x + r.w / 2, 0, r.z - off) };
			case "left":
				return { inside: new THREE.Vector3(r.x + off, 0, r.z + r.d / 2), outside: new THREE.Vector3(r.x - off, 0, r.z + r.d / 2) };
			case "right":
				return {
					inside: new THREE.Vector3(r.x + r.w - off, 0, r.z + r.d / 2),
					outside: new THREE.Vector3(r.x + r.w + off, 0, r.z + r.d / 2),
				};
			default:
				return {
					inside: new THREE.Vector3(r.x + r.w / 2, 0, r.z + r.d - off),
					outside: new THREE.Vector3(r.x + r.w / 2, 0, r.z + r.d + off),
				};
		}
	}

	_buildRoom(r) {
		const g = new THREE.Group();
		g.userData.roomId = r.id;
		this.world.add(g);

		// Carpet for rooms; the open office keeps the wooden floor with a rug-like tint.
		const carpet = this.tex.carpet.clone();
		carpet.needsUpdate = true;
		carpet.repeat.set(r.w / 4, r.d / 4);
		const floor = new THREE.Mesh(
			new THREE.PlaneGeometry(r.w - 0.1, r.d - 0.1),
			new THREE.MeshStandardMaterial({
				color: r.color || "#eeeeee",
				map: r.kind === "open" ? null : carpet,
				transparent: r.kind === "open",
				opacity: r.kind === "open" ? 0.35 : 1,
				roughness: 0.95,
			})
		);
		floor.rotation.x = -Math.PI / 2;
		floor.position.set(r.x + r.w / 2, 0.01, r.z + r.d / 2);
		floor.receiveShadow = true;
		floor.userData.roomId = r.id;
		g.add(floor);
		this.roomFloors.set(r.id, floor);

		// Thin floor border so every area reads as a zone.
		const edge = new THREE.LineSegments(
			new THREE.EdgesGeometry(new THREE.BoxGeometry(r.w, 0.01, r.d)),
			new THREE.LineBasicMaterial({ color: "#8a8174", transparent: true, opacity: 0.5 })
		);
		edge.position.set(r.x + r.w / 2, 0.02, r.z + r.d / 2);
		g.add(edge);

		if (r.walls) this._buildGlassWalls(r, g);

		const label = r.label || ROOM_KINDS[r.kind] || "";
		this._label(label, "aio-room-label", new THREE.Vector3(r.x + r.w / 2, 0.05, r.z + r.d - 0.55), g);

		if (r.kind === "meeting") this._buildMeetingFurniture(r, g);
		if (r.kind === "rest") this._buildBeds(r, g);
	}

	_buildGlassWalls(r, g) {
		const glass = new THREE.MeshStandardMaterial({
			color: "#cfe9f5",
			transparent: true,
			opacity: 0.22,
			roughness: 0.05,
			metalness: 0.1,
			depthWrite: false,
		});
		const frame = this._mat("#5d646e", { metalness: 0.5, roughness: 0.4 });
		const sides = {
			top: { x0: r.x, z0: r.z, x1: r.x + r.w, z1: r.z },
			bottom: { x0: r.x, z0: r.z + r.d, x1: r.x + r.w, z1: r.z + r.d },
			left: { x0: r.x, z0: r.z, x1: r.x, z1: r.z + r.d },
			right: { x0: r.x + r.w, z0: r.z, x1: r.x + r.w, z1: r.z + r.d },
		};
		const segment = (x0, z0, x1, z1) => {
			const len = Math.hypot(x1 - x0, z1 - z0);
			if (len < 0.1) return;
			const s = new THREE.Group();
			const pane = new THREE.Mesh(new THREE.BoxGeometry(len, WALL_HEIGHT - 0.1, 0.05), glass);
			pane.position.y = WALL_HEIGHT / 2;
			pane.renderOrder = 2;
			s.add(pane);
			this._box(len, 0.06, 0.1, frame, 0, WALL_HEIGHT, 0, s);
			this._box(len, 0.08, 0.1, frame, 0, 0.04, 0, s);
			const posts = Math.max(1, Math.round(len / 2.5));
			for (let i = 0; i <= posts; i++) this._box(0.07, WALL_HEIGHT, 0.1, frame, -len / 2 + (i * len) / posts, WALL_HEIGHT / 2, 0, s);
			s.position.set((x0 + x1) / 2, 0, (z0 + z1) / 2);
			s.rotation.y = -Math.atan2(z1 - z0, x1 - x0);
			g.add(s);
		};
		for (const [side, p] of Object.entries(sides)) {
			if (side !== r.door) {
				segment(p.x0, p.z0, p.x1, p.z1);
				continue;
			}
			// Leave a doorway in the middle of this side, with an open glass door leaf beside it.
			const len = Math.hypot(p.x1 - p.x0, p.z1 - p.z0);
			const a = (len - DOOR_WIDTH) / 2 / len;
			const lerp = (t) => [p.x0 + (p.x1 - p.x0) * t, p.z0 + (p.z1 - p.z0) * t];
			const [ax, az] = lerp(a);
			const [bx, bz] = lerp(1 - a);
			segment(p.x0, p.z0, ax, az);
			segment(bx, bz, p.x1, p.z1);
			this._box(Math.abs(bx - ax) + Math.abs(bz - az) + 0.1, 0.12, 0.12, frame, (ax + bx) / 2, WALL_HEIGHT, (az + bz) / 2, g).rotation.y =
				-Math.atan2(bz - az, bx - ax);
		}
	}

	_buildMeetingFurniture(r, g) {
		const cx = r.x + r.w / 2;
		const cz = r.z + r.d / 2;
		const tw = Math.max(2.4, Math.min(r.w - 3.2, 7));
		const td = Math.max(1.2, Math.min(r.d - 3.6, 1.8));
		this._box(tw, 0.08, td, this._mat("#6b4f3a", { roughness: 0.4 }), cx, 0.76, cz, g, 0.03);
		this._cyl(0.12, 0.18, 0.72, "#3c3f44", cx - tw / 3, 0.36, cz, g);
		this._cyl(0.12, 0.18, 0.72, "#3c3f44", cx + tw / 3, 0.36, cz, g);
		// Screen on the far wall.
		this._box(Math.min(3.2, r.w - 2), 1.6, 0.08, this._mat("#1a1d22", { roughness: 0.3 }), cx, 1.7, r.z + 0.2, g);
		this.meetingScreen = this._box(
			Math.min(3.0, r.w - 2.2),
			1.4,
			0.02,
			new THREE.MeshStandardMaterial({ color: "#20334d", emissive: "#3a6fb0", emissiveIntensity: 0.25 }),
			cx,
			1.7,
			r.z + 0.25,
			g
		);
		const per = Math.max(1, Math.floor(tw / 1.15));
		this.meetingSeats = [];
		for (const side of [-1, 1]) {
			for (let i = 0; i < per; i++) {
				const x = cx - tw / 2 + tw / per / 2 + (i * tw) / per;
				const z = cz + side * (td / 2 + 0.6);
				const face = side < 0 ? 0 : Math.PI;
				this._chair(g, x, z, face, "#2f3640");
				this.meetingSeats.push({ pos: new THREE.Vector3(x, 0, z), face, pose: "sit", room: r.id });
			}
		}
		// Heads of the table.
		for (const side of [-1, 1]) {
			const x = cx + side * (tw / 2 + 0.6);
			const face = side < 0 ? Math.PI / 2 : -Math.PI / 2;
			this._chair(g, x, cz, face, "#2f3640");
			this.meetingSeats.push({ pos: new THREE.Vector3(x, 0, cz), face, pose: "sit", room: r.id });
		}
		this._plant(g, r.x + r.w - 0.6, r.z + 0.6);
	}

	_buildBeds(r, g) {
		const n = Math.max(1, Math.floor((r.w - 0.8) / 2));
		this.bedSlots = [];
		for (let i = 0; i < n; i++) {
			const x = r.x + 0.4 + 1 + i * 2;
			const z0 = r.z + 0.4;
			this._box(1.3, 0.35, 2.3, "#8a6a4f", x, 0.18, z0 + 1.15, g, 0.04);
			this._box(1.2, 0.18, 2.2, "#f4f2ee", x, 0.44, z0 + 1.15, g, 0.06);
			this._box(1.2, 0.2, 1.3, "#9fb3d1", x, 0.5, z0 + 1.6, g, 0.06);
			this._box(0.8, 0.14, 0.4, "#ffffff", x, 0.58, z0 + 0.35, g, 0.06);
			this.bedSlots.push({ pos: new THREE.Vector3(x, 0, z0 + 2.15), face: 0, pose: "lie", room: r.id });
		}
	}

	// ------------------------------------------------------------- furniture

	_chair(parent, x, z, face, color = "#2f3640") {
		const g = new THREE.Group();
		const m = this._mat(color, { roughness: 0.6 });
		this._box(0.55, 0.08, 0.55, m, 0, 0.5, 0, g, 0.03);
		this._box(0.55, 0.6, 0.07, m, 0, 0.85, -0.27, g, 0.03); // back rest behind the sitter
		this._cyl(0.04, 0.04, 0.42, "#777c84", 0, 0.27, 0, g, 8);
		this._cyl(0.28, 0.28, 0.04, "#555a60", 0, 0.05, 0, g, 5);
		g.position.set(x, 0, z);
		g.rotation.y = face;
		parent.add(g);
		return g;
	}

	_plant(parent, x, z, scale = 1) {
		const g = new THREE.Group();
		this._cyl(0.28, 0.22, 0.5, "#b8735a", 0, 0.25, 0, g);
		this._cyl(0.26, 0.26, 0.04, "#4b3a2a", 0, 0.5, 0, g);
		const leaf = this._mat("#4f8a4b", { roughness: 0.9 });
		const leaf2 = this._mat("#3f7440", { roughness: 0.9 });
		const blobs = [
			[0, 1.0, 0, 0.42],
			[0.22, 1.3, 0.1, 0.3],
			[-0.2, 1.25, -0.1, 0.32],
			[0.05, 1.55, -0.05, 0.25],
		];
		blobs.forEach(([bx, by, bz, br], i) =>
			this._mesh(new THREE.IcosahedronGeometry(br, 1), i % 2 ? leaf : leaf2, bx, by, bz, g)
		);
		g.scale.setScalar(scale);
		g.position.set(x, 0, z);
		parent.add(g);
		return g;
	}

	_makeFurniture(f) {
		const g = new THREE.Group();
		const accent = f.color;
		switch (f.type) {
			case "desk": {
				this._deskBody(g, accent || "#c9a77c");
				this._chair(g, 0, 0.8, Math.PI);
				break;
			}
			case "plant":
				this._plant(g, 0, 0);
				break;
			case "sofa": {
				const m = this._mat(accent || "#5f7f8f", { roughness: 0.9 });
				this._box(2.6, 0.4, 1, m, 0, 0.3, 0, g, 0.08);
				this._box(2.6, 0.6, 0.25, m, 0, 0.7, 0.4, g, 0.08);
				this._box(0.25, 0.55, 1, m, -1.3, 0.45, 0, g, 0.08);
				this._box(0.25, 0.55, 1, m, 1.3, 0.45, 0, g, 0.08);
				const cushion = this._mat("#e8dcc4");
				this._box(0.45, 0.4, 0.15, cushion, -0.8, 0.7, 0.22, g, 0.06);
				this._box(0.45, 0.4, 0.15, cushion, 0.8, 0.7, 0.22, g, 0.06);
				break;
			}
			case "armchair": {
				const m = this._mat(accent || "#b5764f", { roughness: 0.9 });
				this._box(1, 0.4, 0.95, m, 0, 0.3, 0, g, 0.08);
				this._box(1, 0.6, 0.22, m, 0, 0.7, 0.37, g, 0.08);
				this._box(0.2, 0.45, 0.95, m, -0.45, 0.5, 0, g, 0.06);
				this._box(0.2, 0.45, 0.95, m, 0.45, 0.5, 0, g, 0.06);
				break;
			}
			case "bookshelf": {
				const wood = this._mat(accent || "#7b5b3a", { roughness: 0.7 });
				this._box(1.8, 2.3, 0.08, wood, 0, 1.15, -0.2, g); // back panel against the wall
				this._box(0.08, 2.3, 0.45, wood, -0.86, 1.15, 0, g);
				this._box(0.08, 2.3, 0.45, wood, 0.86, 1.15, 0, g);
				const colors = ["#a23b3b", "#3b6ea2", "#d7a641", "#3e7d5a", "#6c4f8f", "#e0e0d8", "#2f2f2f"];
				for (let s = 0; s < 5; s++) {
					this._box(1.7, 0.05, 0.42, wood, 0, 0.05 + s * 0.52, 0, g);
					if (s === 4) continue;
					let x = -0.78;
					let k = hash(f.id + s);
					while (x < 0.72) {
						const bw = 0.07 + (k % 5) * 0.015;
						const bh = 0.3 + (k % 7) * 0.025;
						this._box(bw, bh, 0.3, this._mat(colors[k % colors.length]), x + bw / 2, 0.08 + s * 0.52 + bh / 2, 0, g);
						x += bw + 0.01;
						k = Math.imul(k, 1103515245) + 12345;
						k >>>= 0;
					}
				}
				break;
			}
			case "coffee_bar": {
				this._box(3.2, 0.95, 0.7, this._mat(accent || "#6d4c37"), 0, 0.475, 0, g, 0.03);
				this._box(3.3, 0.06, 0.8, this._mat("#e9e4dc", { roughness: 0.3 }), 0, 0.98, 0, g, 0.02);
				this._box(0.55, 0.6, 0.45, this._mat("#2b2d31", { metalness: 0.4, roughness: 0.3 }), -0.9, 1.31, 0, g, 0.04);
				this._box(0.4, 0.35, 0.4, this._mat("#b8bcc2", { metalness: 0.6, roughness: 0.3 }), 0.2, 1.18, 0, g, 0.04);
				for (let i = 0; i < 3; i++) this._cyl(0.05, 0.04, 0.1, "#ffffff", 0.8 + i * 0.18, 1.06, 0.1, g, 10);
				this._box(3.2, 0.5, 0.05, this._mat("#cdbfa8"), 0, 1.9, -0.32, g);
				break;
			}
			case "round_table": {
				this._cyl(0.7, 0.7, 0.06, this._mat(accent || "#e8e2d6", { roughness: 0.4 }), 0, 0.74, 0, g, 28);
				this._cyl(0.06, 0.06, 0.7, "#3c3f44", 0, 0.37, 0, g, 10);
				this._cyl(0.35, 0.35, 0.04, "#3c3f44", 0, 0.02, 0, g, 18);
				this._chair(g, 0, -1, 0, "#c48b5a");
				this._chair(g, 0, 1, Math.PI, "#c48b5a");
				break;
			}
			case "rug": {
				const rug = new THREE.Mesh(
					new THREE.CircleGeometry(1.8, 40),
					new THREE.MeshStandardMaterial({ color: accent || "#b9664b", roughness: 1 })
				);
				rug.rotation.x = -Math.PI / 2;
				rug.position.y = 0.025;
				rug.scale.set(1.3, 1, 1);
				rug.receiveShadow = true;
				g.add(rug);
				const inner = new THREE.Mesh(
					new THREE.RingGeometry(1.2, 1.35, 40),
					new THREE.MeshStandardMaterial({ color: "#efe1c6", roughness: 1 })
				);
				inner.rotation.x = -Math.PI / 2;
				inner.position.y = 0.03;
				inner.scale.set(1.3, 1, 1);
				g.add(inner);
				break;
			}
			case "lamp": {
				this._cyl(0.25, 0.25, 0.04, "#3c3f44", 0, 0.02, 0, g, 16);
				this._cyl(0.025, 0.025, 1.7, "#3c3f44", 0, 0.87, 0, g, 8);
				const shade = new THREE.MeshStandardMaterial({ color: "#f4e6c8", emissive: "#ffd58a", emissiveIntensity: 0.2 });
				this._cyl(0.22, 0.32, 0.38, shade, 0, 1.8, 0, g, 18);
				g.userData.lampShade = shade;
				break;
			}
			case "whiteboard": {
				this._box(2.2, 1.2, 0.05, this._mat("#fbfbf8", { roughness: 0.2 }), 0, 1.45, 0, g);
				this._box(2.3, 0.06, 0.08, "#9aa0a6", 0, 2.08, 0, g);
				this._box(2.3, 0.06, 0.12, "#9aa0a6", 0, 0.83, 0.03, g);
				this._box(0.05, 0.85, 0.05, "#9aa0a6", -1.05, 0.42, 0, g);
				this._box(0.05, 0.85, 0.05, "#9aa0a6", 1.05, 0.42, 0, g);
				const ink = ["#2f6bff", "#e4572e", "#3d9a50"];
				ink.forEach((c, i) => this._box(0.9 - i * 0.2, 0.03, 0.01, this._mat(c), -0.4 + i * 0.1, 1.75 - i * 0.2, 0.03, g));
				break;
			}
			case "water_cooler": {
				this._box(0.45, 1, 0.45, this._mat("#e9ecef"), 0, 0.5, 0, g, 0.04);
				const water = new THREE.MeshStandardMaterial({ color: "#7cc3ea", transparent: true, opacity: 0.6, roughness: 0.1 });
				this._cyl(0.2, 0.2, 0.5, water, 0, 1.27, 0, g, 18);
				break;
			}
			case "printer": {
				this._box(0.8, 0.7, 0.6, this._mat("#d9dde2"), 0, 0.35, 0, g, 0.03);
				this._box(0.7, 0.3, 0.55, this._mat("#5c636b"), 0, 0.85, 0, g, 0.03);
				this._box(0.5, 0.02, 0.3, "#ffffff", 0, 1.01, 0.05, g);
				break;
			}
		}
		return g;
	}

	_addFurnitureObj(f) {
		const g = this._makeFurniture(f);
		g.position.set(f.x, 0, f.z);
		g.rotation.y = f.rot || 0;
		g.userData.furnitureId = f.id;
		g.traverse((o) => (o.userData.furnitureId = f.id));
		this.world.add(g);
		this.furnitureObjs.set(f.id, g);
		return g;
	}

	_deskBody(g, color = "#c9a77c", withMonitor = false) {
		const top = this._mat(color, { roughness: 0.45 });
		const leg = this._mat("#3c3f44", { metalness: 0.4, roughness: 0.5 });
		this._box(1.9, 0.06, 0.95, top, 0, 0.75, 0, g, 0.02);
		for (const [lx, lz] of [
			[-0.88, -0.4],
			[0.88, -0.4],
			[-0.88, 0.4],
			[0.88, 0.4],
		])
			this._box(0.05, 0.72, 0.05, leg, lx, 0.36, lz, g);
		this._box(1.7, 0.3, 0.03, this._mat("#b39470"), 0, 0.55, -0.44, g);
		if (!withMonitor) return null;
		this._box(0.08, 0.32, 0.08, leg, 0, 0.94, -0.28, g);
		this._box(0.3, 0.02, 0.2, leg, 0, 0.79, -0.28, g);
		this._box(0.85, 0.5, 0.04, this._mat("#1d2026", { roughness: 0.3 }), 0, 1.25, -0.3, g, 0.01);
		const screen = new THREE.MeshStandardMaterial({ color: "#20252c", emissive: "#4aa3ff", emissiveIntensity: 0, roughness: 0.2 });
		this._box(0.78, 0.43, 0.01, screen, 0, 1.25, -0.275, g);
		this._box(0.55, 0.02, 0.18, this._mat("#2c2f35"), 0, 0.79, 0.05, g, 0.005);
		this._box(0.08, 0.02, 0.12, this._mat("#2c2f35"), 0.42, 0.79, 0.05, g, 0.005);
		this._cyl(0.045, 0.04, 0.1, "#ffffff", -0.65, 0.83, -0.05, g, 12);
		return screen;
	}

	// ------------------------------------------------------------- desks

	_deskZones() {
		// Each agent sits in its department's room, or in the open office.
		const zones = new Map();
		const open = this._room("open") || this.layout.rooms.find((r) => r.kind === "department") || this.layout.rooms[0];
		for (const a of this.agents) {
			const dept = this.layout.rooms.find((r) => r.kind === "department" && r.department && r.department === a.department);
			const room = dept || open;
			if (!room) continue;
			if (!zones.has(room.id)) zones.set(room.id, []);
			zones.get(room.id).push(a);
		}
		return zones;
	}

	_buildDesks() {
		this.deskSeats = new Map();
		for (const [roomId, agents] of this._deskZones()) {
			const r = this._roomById(roomId);
			const cols = Math.min(agents.length, Math.max(1, Math.floor((r.w - 0.6) / DESK_GAP_X)));
			const left = r.x + (r.w - cols * DESK_GAP_X) / 2; // centre the desk rows in the area
			agents
				.slice()
				.sort((a, b) => (a.desk || 0) - (b.desk || 0) || String(a.agent_name).localeCompare(b.agent_name))
				.forEach((a, i) => {
					const col = i % cols;
					const row = Math.floor(i / cols);
					const x = left + DESK_GAP_X / 2 + col * DESK_GAP_X;
					const z = r.z + 2.2 + row * DESK_GAP_Z;
					const g = new THREE.Group();
					const screen = this._deskBody(g, "#c9a77c", true);
					this._chair(g, 0, 0.85, Math.PI, a.color || "#2f3640");
					// A small name card on the desk.
					this._box(0.32, 0.1, 0.02, this._mat(a.color || "#4f7cff"), 0.6, 0.83, 0.38, g);
					g.position.set(x, 0, z);
					this.world.add(g);
					this.monitors.set(a.name, screen);
					this.deskSeats.set(a.name, { pos: new THREE.Vector3(x, 0, z + 0.85), face: Math.PI, pose: "sit", room: r.id });
				});
		}
	}

	_deskSignature(agents) {
		return agents
			.map((a) => [a.name, a.department || "", a.desk || 0, a.color || ""].join(":"))
			.sort()
			.join("|");
	}

	// ------------------------------------------------------------ characters

	_makeRing(color = 0x2f6bff) {
		const ring = new THREE.Mesh(
			new THREE.RingGeometry(0.55, 0.72, 40),
			new THREE.MeshBasicMaterial({ color, side: THREE.DoubleSide, transparent: true, opacity: 0.9 })
		);
		ring.rotation.x = -Math.PI / 2;
		ring.position.y = 0.04;
		ring.visible = false;
		return ring;
	}

	_makeCharacter(a) {
		const h = hash(a.name);
		const skin = new THREE.MeshStandardMaterial({ color: pick(SKIN, h), roughness: 0.7, transparent: true });
		const shirt = new THREE.MeshStandardMaterial({ color: a.color || "#4f7cff", roughness: 0.8, transparent: true });
		const pants = new THREE.MeshStandardMaterial({ color: pick(PANTS, h >>> 3), roughness: 0.85, transparent: true });
		const hair = new THREE.MeshStandardMaterial({ color: pick(HAIR, h >>> 5), roughness: 0.9, transparent: true });
		const shoe = new THREE.MeshStandardMaterial({ color: "#222222", roughness: 0.6, transparent: true });
		const mats = [skin, shirt, pants, hair, shoe];

		const root = new THREE.Group();
		root.rotation.order = "YXZ";
		const body = new THREE.Group();
		root.add(body);
		const add = (geo, mat, x, y, z, parent = body) => {
			const m = new THREE.Mesh(geo, mat);
			m.position.set(x, y, z);
			m.castShadow = true;
			m.userData.agent = a.name;
			parent.add(m);
			return m;
		};

		// Legs hang from hip pivots so they can swing and bend forward to sit.
		const legs = [-0.13, 0.13].map((x) => {
			const pivot = new THREE.Group();
			pivot.position.set(x, 0.92, 0);
			body.add(pivot);
			add(new THREE.CapsuleGeometry(0.11, 0.62, 4, 10), pants, 0, -0.42, 0, pivot);
			add(new THREE.BoxGeometry(0.17, 0.1, 0.3), shoe, 0, -0.86, 0.06, pivot);
			return pivot;
		});
		add(new THREE.CapsuleGeometry(0.25, 0.42, 6, 14), shirt, 0, 1.3, 0).scale.set(1, 1, 0.72);
		const arms = [-0.34, 0.34].map((x) => {
			const pivot = new THREE.Group();
			pivot.position.set(x, 1.58, 0);
			body.add(pivot);
			add(new THREE.CapsuleGeometry(0.075, 0.48, 4, 10), shirt, 0, -0.3, 0, pivot);
			add(new THREE.SphereGeometry(0.075, 10, 8), skin, 0, -0.62, 0, pivot);
			return pivot;
		});
		add(new THREE.CylinderGeometry(0.08, 0.09, 0.12, 10), skin, 0, 1.72, 0);
		const head = add(new THREE.SphereGeometry(0.21, 22, 16), skin, 0, 1.96, 0);
		head.scale.set(1, 1.08, 1);
		// Hair styles: short, long, bun, cropped.
		const style = (h >>> 9) % 4;
		const cap = add(new THREE.SphereGeometry(0.225, 20, 12, 0, Math.PI * 2, 0, Math.PI / 2), hair, 0, 1.99, -0.01);
		cap.scale.set(1, style === 3 ? 0.7 : 1.05, 1.02);
		if (style === 1) add(new THREE.BoxGeometry(0.4, 0.42, 0.12), hair, 0, 1.82, -0.16);
		if (style === 2) add(new THREE.SphereGeometry(0.1, 12, 10), hair, 0, 2.14, -0.16);
		// Eyes so the facing direction reads.
		const eye = new THREE.MeshStandardMaterial({ color: "#1b1b1b" });
		add(new THREE.SphereGeometry(0.025, 8, 6), eye, -0.075, 1.98, 0.195);
		add(new THREE.SphereGeometry(0.025, 8, 6), eye, 0.075, 1.98, 0.195);

		root.userData.agent = a.name;
		this.scene.add(root);

		// Name tag and speech bubble live on a separate anchor so they stay upright whatever the pose.
		const tag = new THREE.Object3D();
		const nameDiv = document.createElement("div");
		nameDiv.className = "aio-name";
		tag.add(new CSS2DObject(nameDiv));
		const bubbleWrap = document.createElement("div");
		bubbleWrap.className = "aio-bubble-wrap";
		const bubbleDiv = document.createElement("div");
		bubbleDiv.className = "aio-bubble";
		bubbleWrap.appendChild(bubbleDiv);
		tag.add(new CSS2DObject(bubbleWrap));
		this.scene.add(tag);

		return {
			root,
			body,
			legs,
			arms,
			mats,
			shirt,
			tag,
			nameDiv,
			bubbleDiv,
			path: [],
			slot: null,
			slotKey: "",
			data: a,
			phase: (h % 100) / 10,
		};
	}

	_slotFor(a, index) {
		const lounge = this._room("lounge") || this._room("open") || this.layout.rooms[0];
		const ring = (r, i, radius = 1.6) => {
			const c = new THREE.Vector3(r.x + r.w / 2, 0, r.z + r.d / 2);
			const ang = i * 2.4;
			const rad = radius + Math.floor(i / 6) * 1.1;
			const pos = new THREE.Vector3(c.x + Math.cos(ang) * rad, 0, c.z + Math.sin(ang) * rad);
			return { pos, face: Math.atan2(c.x - pos.x, c.z - pos.z), pose: "stand", room: r.id };
		};
		switch (a.place) {
			case "desk":
				return this.deskSeats.get(a.name) || ring(lounge, index);
			case "meeting": {
				if (this.meetingSeats.length) return this.meetingSeats[index % this.meetingSeats.length];
				return ring(this._room("meeting") || lounge, index);
			}
			case "library": {
				const r = this._room("library");
				if (!r) return ring(lounge, index);
				const per = Math.max(1, Math.floor((r.w - 1) / 1.5));
				const pos = new THREE.Vector3(r.x + 1.2 + (index % per) * 1.5, 0, r.z + 2 + Math.floor(index / per) * 1.4);
				return { pos, face: Math.PI, pose: "stand", room: r.id };
			}
			case "bed": {
				if (this.bedSlots.length) return this.bedSlots[index % this.bedSlots.length];
				return ring(lounge, index);
			}
			default:
				return ring(lounge, index);
		}
	}

	_roomAt(p) {
		// Smallest walled room that contains the point.
		let best = null;
		for (const r of this.layout.rooms) {
			if (!r.walls) continue;
			if (p.x > r.x && p.x < r.x + r.w && p.z > r.z && p.z < r.z + r.d) {
				if (!best || r.w * r.d < best.w * best.d) best = r;
			}
		}
		return best;
	}

	_route(from, to) {
		// Walk out through the door of the room you are in, and in through the door of the room you go to.
		const path = [];
		const a = this._roomAt(from);
		const b = this._roomAt(to);
		if (a && a !== b) {
			const d = this._doorPoints(a);
			path.push(d.inside, d.outside);
		}
		if (b && a !== b) {
			const d = this._doorPoints(b);
			path.push(d.outside, d.inside);
		}
		path.push(to.clone());
		return path;
	}

	_assignTargets() {
		const perPlace = {};
		for (const a of this.agents) {
			const c = this.characters.get(a.name);
			if (!c) continue;
			const idx = (perPlace[a.place] = (perPlace[a.place] ?? -1) + 1);
			const slot = this._slotFor(a, idx);
			const key = `${slot.pos.x.toFixed(2)},${slot.pos.z.toFixed(2)},${slot.pose}`;
			if (key !== c.slotKey) {
				c.slotKey = key;
				c.slot = slot;
				if (c.fresh) {
					c.root.position.set(slot.pos.x, 0, slot.pos.z);
					c.root.rotation.y = slot.face;
					c.path = [];
				} else {
					c.path = this._route(c.root.position, slot.pos);
				}
			}
			c.fresh = false;
		}
	}

	update(state) {
		this.sleeping = !!state.sleeping;
		this._applyLighting();
		const agents = state.agents || [];
		const sig = this._deskSignature(agents);
		this.agents = agents;

		const seen = new Set();
		for (const a of agents) {
			seen.add(a.name);
			let c = this.characters.get(a.name);
			if (!c) {
				c = this._makeCharacter(a);
				const open = this._room("open") || this.layout.rooms[0];
				const start = open
					? new THREE.Vector3(open.x + open.w / 2, 0, open.z + open.d - 1)
					: new THREE.Vector3(0, 0, 0);
				c.root.position.copy(start);
				c.fresh = true; // appears at its place instead of walking in from the door
				this.characters.set(a.name, c);
			}
			c.data = a;
			c.shirt.color.set(a.color || "#4f7cff");
			const paused = a.state === "paused";
			for (const m of c.mats) m.opacity = paused ? 0.45 : 1;

			c.nameDiv.textContent = a.agent_name;
			let bubble = "";
			if (a.state === "sleeping") bubble = "Zzz…";
			else if (paused) bubble = __("Paused");
			else if (a.current_task) {
				const t = a.current_task.title || "";
				bubble = (a.current_task.status === "Waiting Approval" ? "⏳ " : "") + (t.length > 30 ? t.slice(0, 28) + "…" : t);
			}
			c.bubbleDiv.textContent = bubble;
			c.bubbleDiv.parentElement.style.display = bubble ? "" : "none";
		}
		for (const [name, c] of this.characters) {
			if (!seen.has(name)) {
				this._dispose(c.root);
				this._dispose(c.tag);
				this.scene.remove(c.root, c.tag);
				this.characters.delete(name);
			}
		}

		if (sig !== this._lastDeskSig) {
			this._lastDeskSig = sig;
			this._rebuild();
		} else {
			this._assignTargets();
		}
		for (const [name, screen] of this.monitors) {
			const c = this.characters.get(name);
			screen.emissiveIntensity = c && c.data.state === "working" ? 0.9 : 0.05;
		}
		this.select(this.selected && this.characters.has(this.selected) ? this.selected : null, false);
	}

	select(name, notify = true) {
		this.selected = name;
		for (const [n, c] of this.characters) c.nameDiv.classList.toggle("aio-selected", n === name);
		if (notify) this.onSelect(name);
	}

	// -------------------------------------------------------------- lighting

	setLighting(mode) {
		this.layout.lighting = mode;
		this._applyLighting();
	}

	_applyLighting() {
		const mode = this.layout.lighting || "auto";
		const night = mode === "night" || (mode === "auto" && this.sleeping);
		this.night = night;
		this.scene.background = new THREE.Color(night ? "#1b2436" : "#e9eef2");
		// At night the office lights stay on: warm interior, dark blue outside.
		this.hemi.intensity = night ? 1.0 : 1.4;
		this.hemi.color.set(night ? "#ffe9c7" : "#ffffff");
		this.hemi.groundColor.set(night ? "#3b4660" : "#b8a88f");
		this.sun.intensity = night ? 0.6 : 2.2;
		this.sun.color.set(night ? "#9fb4ff" : "#fff4e0");
		if (this.windowMat) {
			this.windowMat.color.set(night ? "#1d2a44" : "#bfe1f2");
			this.windowMat.emissiveIntensity = night ? 0.05 : 0.25;
		}
		for (const g of this.furnitureObjs?.values() || []) {
			if (g.userData.lampShade) g.userData.lampShade.emissiveIntensity = night ? 1.4 : 0.2;
		}
	}

	// ------------------------------------------------------------------ view

	setView(view, animate = true) {
		this.view = view;
		this._userMoved = false;
		localStorage.setItem("ai_office_view", view);
		const b = this.b || this._bounds();
		const c = this.center || new THREE.Vector3();
		// Distance that fits the whole building in the view, for this aspect ratio.
		const W = b.x1 - b.x0 + 2;
		const D = b.z1 - b.z0 + 2;
		const vfov = THREE.MathUtils.degToRad(this.camera.fov);
		const hfov = 2 * Math.atan(Math.tan(vfov / 2) * this.camera.aspect);
		const elev = view === "top" ? Math.PI / 2 : THREE.MathUtils.degToRad(52);
		const fitW = W / 2 / Math.tan(hfov / 2);
		const fitD = ((D * Math.sin(elev)) / 2 + (view === "top" ? 0 : 2)) / Math.tan(vfov / 2);
		const dist = Math.min(this.controls.maxDistance, Math.max(fitW, fitD) * 1.04);
		const to =
			view === "top"
				? new THREE.Vector3(c.x, dist, c.z + 0.01)
				: new THREE.Vector3(c.x, dist * Math.sin(elev), c.z + dist * Math.cos(elev));
		this.controls.enableRotate = view !== "top";
		this.controls.maxPolarAngle = view === "top" ? 0.0001 : Math.PI / 2.3;
		this.controls.minPolarAngle = 0;
		if (!animate) {
			this.camera.position.copy(to);
			this.controls.target.copy(c);
			this.controls.update();
			return;
		}
		this._camAnim = { from: this.camera.position.clone(), to, fromT: this.controls.target.clone(), toT: c.clone(), t: 0 };
	}

	toggleView() {
		this.setView(this.view === "top" ? "angled" : "top");
		return this.view;
	}

	zoom(factor) {
		this._userMoved = true;
		const dir = this.camera.position.clone().sub(this.controls.target);
		const len = THREE.MathUtils.clamp(dir.length() * factor, this.controls.minDistance, this.controls.maxDistance);
		this.camera.position.copy(this.controls.target).add(dir.setLength(len));
	}

	// ---------------------------------------------------------------- design

	setDesignMode(on) {
		this.design = on;
		this.drawing = false;
		this.designSel = null;
		this._refreshDesignRing();
		this.container.classList.toggle("aio-designing", on);
	}

	startDrawRoom(done) {
		this.drawing = true;
		this._drawDone = done;
		this.container.classList.add("aio-drawing");
	}

	addFurniture(type) {
		const t = this.controls.target;
		const f = { id: "f" + Date.now().toString(36), type, x: snap(t.x, 0.25), z: snap(t.z, 0.25), rot: 0 };
		this.layout.furniture.push(f);
		this._addFurnitureObj(f);
		this._applyLighting();
		this._setDesignSel({ kind: "furniture", id: f.id });
	}

	rotateSelected(delta = Math.PI / 4) {
		const s = this.designSel;
		if (!s || s.kind !== "furniture") return;
		const f = this.layout.furniture.find((x) => x.id === s.id);
		f.rot = ((f.rot || 0) + delta) % (Math.PI * 2);
		this.furnitureObjs.get(f.id).rotation.y = f.rot;
	}

	removeSelected() {
		const s = this.designSel;
		if (!s) return;
		if (s.kind === "furniture") {
			this.layout.furniture = this.layout.furniture.filter((x) => x.id !== s.id);
		} else {
			this.layout.rooms = this.layout.rooms.filter((x) => x.id !== s.id);
		}
		this._setDesignSel(null);
		this._rebuild();
	}

	updateRoom(id, patch) {
		const r = this._roomById(id);
		if (!r) return;
		Object.assign(r, patch);
		this._rebuild();
	}

	addRoom(room) {
		room.id = room.id || "r" + Date.now().toString(36);
		this.layout.rooms.push(room);
		this._rebuild();
		this._setDesignSel({ kind: "room", id: room.id });
		return room;
	}

	setColors({ floor_color, wall_color }) {
		if (floor_color) this.layout.floor_color = floor_color;
		if (wall_color) this.layout.wall_color = wall_color;
		this._rebuild();
	}

	selectedItem() {
		const s = this.designSel;
		if (!s) return null;
		return s.kind === "room"
			? { kind: "room", item: this._roomById(s.id) }
			: { kind: "furniture", item: this.layout.furniture.find((x) => x.id === s.id) };
	}

	_setDesignSel(sel) {
		this.designSel = sel;
		this._refreshDesignRing();
		this.onDesignSelect(this.selectedItem());
	}

	_refreshDesignRing() {
		if (!this.designRing) return;
		const s = this.designSel;
		this.designRing.visible = false;
		if (this._roomOutline) {
			this.scene.remove(this._roomOutline);
			this._roomOutline.geometry.dispose();
			this._roomOutline = null;
		}
		if (!this.design || !s) return;
		if (s.kind === "furniture") {
			const g = this.furnitureObjs.get(s.id);
			if (!g) return;
			this.designRing.visible = true;
			this.designRing.scale.setScalar(2);
			this.designRing.position.set(g.position.x, 0.06, g.position.z);
		} else {
			const r = this._roomById(s.id);
			if (!r) return;
			this._roomOutline = new THREE.LineSegments(
				new THREE.EdgesGeometry(new THREE.BoxGeometry(r.w, 0.05, r.d)),
				new THREE.LineBasicMaterial({ color: 0xff8a00 })
			);
			this._roomOutline.position.set(r.x + r.w / 2, 0.08, r.z + r.d / 2);
			this.scene.add(this._roomOutline);
		}
	}

	// ----------------------------------------------------------------- input

	_setPointer(e) {
		const rect = this.renderer.domElement.getBoundingClientRect();
		this.pointer.set(((e.clientX - rect.left) / rect.width) * 2 - 1, -((e.clientY - rect.top) / rect.height) * 2 + 1);
		this.raycaster.setFromCamera(this.pointer, this.camera);
	}

	_groundPoint() {
		const p = new THREE.Vector3();
		return this.raycaster.ray.intersectPlane(this.groundPlane, p) ? p : null;
	}

	_onPointerDown(e) {
		if (e.button !== 0) return;
		this._setPointer(e);
		this._down = { x: e.clientX, y: e.clientY };
		if (!this.design) return;

		const p = this._groundPoint();
		if (this.drawing && p) {
			this.controls.enabled = false;
			this._draw = { x0: snap(p.x, 0.5), z0: snap(p.z, 0.5), x1: snap(p.x, 0.5), z1: snap(p.z, 0.5) };
			this._drawPreview = new THREE.Mesh(
				new THREE.PlaneGeometry(1, 1),
				new THREE.MeshBasicMaterial({ color: 0xff8a00, transparent: true, opacity: 0.25, side: THREE.DoubleSide })
			);
			this._drawPreview.rotation.x = -Math.PI / 2;
			this.scene.add(this._drawPreview);
			return;
		}

		const furnitureMeshes = [];
		for (const g of this.furnitureObjs.values()) g.traverse((o) => o.isMesh && furnitureMeshes.push(o));
		const hitF = this.raycaster.intersectObjects(furnitureMeshes, false)[0];
		if (hitF && p) {
			const id = hitF.object.userData.furnitureId;
			const f = this.layout.furniture.find((x) => x.id === id);
			this._setDesignSel({ kind: "furniture", id });
			this._drag = { kind: "furniture", item: f, dx: f.x - p.x, dz: f.z - p.z };
			this.controls.enabled = false;
			return;
		}
		const floors = [...this.roomFloors.values()];
		const hitR = this.raycaster.intersectObjects(floors, false).sort((a, b) => {
			const ra = this._roomById(a.object.userData.roomId);
			const rb = this._roomById(b.object.userData.roomId);
			return ra.w * ra.d - rb.w * rb.d; // the smallest room under the pointer wins
		})[0];
		if (hitR && p) {
			const r = this._roomById(hitR.object.userData.roomId);
			this._setDesignSel({ kind: "room", id: r.id });
			this._drag = { kind: "room", item: r, dx: r.x - p.x, dz: r.z - p.z, moved: false, startX: r.x, startZ: r.z };
			this.controls.enabled = false;
		}
	}

	_onPointerMove(e) {
		if (!this._drag && !this._draw) return;
		this._setPointer(e);
		const p = this._groundPoint();
		if (!p) return;
		if (this._draw) {
			this._draw.x1 = snap(p.x, 0.5);
			this._draw.z1 = snap(p.z, 0.5);
			const d = this._draw;
			const w = Math.max(0.5, Math.abs(d.x1 - d.x0));
			const dd = Math.max(0.5, Math.abs(d.z1 - d.z0));
			this._drawPreview.scale.set(w, dd, 1);
			this._drawPreview.position.set((d.x0 + d.x1) / 2, 0.1, (d.z0 + d.z1) / 2);
			return;
		}
		const d = this._drag;
		if (d.kind === "furniture") {
			d.item.x = snap(p.x + d.dx, 0.25);
			d.item.z = snap(p.z + d.dz, 0.25);
			this.furnitureObjs.get(d.item.id).position.set(d.item.x, 0, d.item.z);
			this._refreshDesignRing();
		} else {
			const nx = snap(p.x + d.dx, 0.5);
			const nz = snap(p.z + d.dz, 0.5);
			if (nx !== d.item.x || nz !== d.item.z) {
				d.item.x = nx;
				d.item.z = nz;
				d.moved = true;
				// Move the room's group live; rebuild once on release.
				const g = this.world.children.find((o) => o.userData.roomId === d.item.id);
				if (g) g.position.set(nx - d.startX, 0, nz - d.startZ);
				this._refreshDesignRing();
			}
		}
	}

	_onPointerUp(e) {
		if (this._draw) {
			const d = this._draw;
			this.scene.remove(this._drawPreview);
			this._drawPreview.geometry.dispose();
			this._draw = null;
			this.drawing = false;
			this.controls.enabled = true;
			this.container.classList.remove("aio-drawing");
			const rect = { x: Math.min(d.x0, d.x1), z: Math.min(d.z0, d.z1), w: Math.abs(d.x1 - d.x0), d: Math.abs(d.z1 - d.z0) };
			if (rect.w >= 3 && rect.d >= 3 && this._drawDone) this._drawDone(rect);
			else frappe.show_alert({ message: __("Drag a bigger area (at least 3 × 3)."), indicator: "orange" });
			return;
		}
		if (this._drag) {
			const d = this._drag;
			this._drag = null;
			this.controls.enabled = true;
			if (d.kind === "room" && d.moved) this._rebuild();
			return;
		}
		// A click without dragging selects a person.
		if (!this.design && this._down && Math.hypot(e.clientX - this._down.x, e.clientY - this._down.y) < 5) {
			this._setPointer(e);
			const meshes = [];
			for (const c of this.characters.values()) c.root.traverse((o) => o.isMesh && meshes.push(o));
			const hit = this.raycaster.intersectObjects(meshes, false)[0];
			this.select(hit ? hit.object.userData.agent : null);
		}
	}

	_onKeyDown(e) {
		const tag = (e.target && e.target.tagName) || "";
		if (/INPUT|TEXTAREA|SELECT/.test(tag) || e.target.isContentEditable) return;
		if (!this.container.isConnected || !this.container.offsetParent) return;
		if (e.key === "t" || e.key === "T") {
			this.toggleView();
			this.onViewChange && this.onViewChange(this.view);
		}
		if (!this.design) return;
		if (e.key === "r" || e.key === "R") this.rotateSelected();
		if ((e.key === "Delete" || e.key === "Backspace") && this.designSel && this.designSel.kind === "furniture") {
			e.preventDefault();
			this.removeSelected();
		}
	}

	// ------------------------------------------------------------------ loop

	_tick() {
		const dt = Math.min(this.clock.getDelta(), 0.1);
		const t = this.clock.elapsedTime;

		if (this._camAnim) {
			const a = this._camAnim;
			a.t = Math.min(1, a.t + dt / 0.7);
			const k = a.t < 0.5 ? 2 * a.t * a.t : 1 - Math.pow(-2 * a.t + 2, 2) / 2;
			this.camera.position.lerpVectors(a.from, a.to, k);
			this.controls.target.lerpVectors(a.fromT, a.toT, k);
			if (a.t >= 1) this._camAnim = null;
		}

		for (const c of this.characters.values()) this._animate(c, dt, t);

		const sel = this.selected && this.characters.get(this.selected);
		this.ringObj.visible = !!sel;
		if (sel) this.ringObj.position.set(sel.root.position.x, 0.04, sel.root.position.z);

		this.controls.update();
		this.renderer.render(this.scene, this.camera);
		this.labels.render(this.scene, this.camera);
	}

	_animate(c, dt, t) {
		const pos = c.root.position;
		const ph = t + c.phase;
		let walking = false;
		if (c.path.length) {
			const next = c.path[0];
			const flat = new THREE.Vector3(next.x - pos.x, 0, next.z - pos.z);
			const dist = flat.length();
			if (dist < 0.05) {
				c.path.shift();
			} else {
				walking = true;
				pos.addScaledVector(flat.normalize(), Math.min(dist, WALK_SPEED * dt));
				this._turn(c, Math.atan2(flat.x, flat.z), dt * 10);
			}
		}

		const pose = walking ? "walk" : (c.slot && c.slot.pose) || "stand";
		const lerp = (cur, to, k = dt * 10) => cur + (to - cur) * Math.min(1, k);
		let legX = 0;
		let armX = 0;
		let armZ = 0.06;
		let rootY = 0;
		let rootX = 0;
		if (pose === "walk") {
			const s = Math.sin(ph * 9);
			legX = s * 0.55;
			armX = -s * 0.45;
			rootY = Math.abs(Math.cos(ph * 9)) * 0.05;
		} else if (pose === "sit") {
			legX = -Math.PI / 2;
			rootY = -0.42;
			const working = c.data.state === "working" && c.data.place === "desk";
			armX = working ? -1.15 + Math.sin(ph * 14) * 0.06 : -0.5;
		} else if (pose === "lie") {
			rootX = -Math.PI / 2;
			rootY = 0.62;
			armZ = 0.12;
		} else {
			armX = Math.sin(ph * 1.3) * 0.04;
		}
		if (!walking && c.slot) this._turn(c, c.slot.face, dt * 6);

		c.legs[0].rotation.x = lerp(c.legs[0].rotation.x, legX);
		c.legs[1].rotation.x = lerp(c.legs[1].rotation.x, pose === "walk" ? -legX : legX);
		c.arms[0].rotation.x = lerp(c.arms[0].rotation.x, armX);
		c.arms[1].rotation.x = lerp(c.arms[1].rotation.x, pose === "walk" ? -armX : armX + (pose === "sit" ? Math.sin(ph * 14 + 1) * 0.06 : 0));
		c.arms[0].rotation.z = -armZ;
		c.arms[1].rotation.z = armZ;
		c.root.rotation.x = lerp(c.root.rotation.x, rootX, dt * 5);
		pos.y = lerp(pos.y, rootY, dt * 8);
		// Breathing.
		c.body.scale.y = 1 + Math.sin(ph * 2) * 0.006;

		const tagY = pose === "lie" ? 1.3 : pose === "sit" ? 2.05 : 2.5;
		c.tag.position.set(pos.x, tagY, pos.z);
	}

	_turn(c, target, k) {
		let d = target - c.root.rotation.y;
		d = Math.atan2(Math.sin(d), Math.cos(d));
		c.root.rotation.y += d * Math.min(1, k);
	}

	resize() {
		const { clientWidth: w, clientHeight: h } = this.container;
		if (!w || !h) return;
		this.camera.aspect = w / h;
		this.camera.updateProjectionMatrix();
		// Keep the whole building framed until the user moves the camera themselves.
		if (!this._userMoved) this.setView(this.view, false);
		this.renderer.setSize(w, h);
		this.labels.setSize(w, h);
	}

	destroy() {
		this.renderer.setAnimationLoop(null);
		window.removeEventListener("resize", this._resize);
		window.removeEventListener("keydown", this._onKey);
		this._observer.disconnect();
		this.renderer.dispose();
		this.container.innerHTML = "";
	}
}
