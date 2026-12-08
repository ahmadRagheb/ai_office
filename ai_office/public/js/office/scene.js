// The AI Office 3D scene. Simple shapes only: no external assets.
import * as THREE from "three";
import { OrbitControls } from "three/examples/jsm/controls/OrbitControls.js";
import { CSS2DObject, CSS2DRenderer } from "three/examples/jsm/renderers/CSS2DRenderer.js";

const DESK_COLS = 6;
const DESK_GAP_X = 4;
const DESK_GAP_Z = 3.6;
const WALK_SPEED = 4; // units per second

// Room layout on the floor (x, z). Sizes in scene units.
const ROOMS = {
	manager_office: { label: "Manager's office", x: -15, z: -11, w: 8, d: 7, color: 0xe8dcc8 },
	meeting: { label: "Meeting room", x: -5, z: -11, w: 11, d: 7, color: 0xd6e4f0 },
	library: { label: "Library & training", x: 8, z: -11, w: 10, d: 7, color: 0xe6dcef },
	open_office: { label: "Open office", x: -15, z: -2, w: 24, d: 14, color: 0xf2f2ee },
	break_room: { label: "Break room", x: 11, z: -2, w: 7, d: 7, color: 0xdff0e0 },
	sleep: { label: "Sleeping quarters", x: 11, z: 7, w: 7, d: 5, color: 0xdcdff2 },
};

function roomCenter(r) {
	return new THREE.Vector3(r.x + r.w / 2, 0, r.z + r.d / 2);
}

export class OfficeScene {
	constructor(container, { onSelect } = {}) {
		this.container = container;
		this.onSelect = onSelect || (() => {});
		this.characters = new Map(); // agent name -> {group, body, head, label, bubble, target, data}
		this.selected = null;
		this.clock = new THREE.Clock();
		this._init();
	}

	_init() {
		const { clientWidth: w, clientHeight: h } = this.container;
		this.scene = new THREE.Scene();
		this.dark = document.documentElement.getAttribute("data-theme") === "dark";

		this.camera = new THREE.PerspectiveCamera(45, w / h, 0.1, 500);
		this.camera.position.set(1.5, 25, 24);

		this.renderer = new THREE.WebGLRenderer({ antialias: true });
		this.renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
		this.renderer.setSize(w, h);
		this.container.appendChild(this.renderer.domElement);

		this.labels = new CSS2DRenderer();
		this.labels.setSize(w, h);
		Object.assign(this.labels.domElement.style, { position: "absolute", top: "0", left: "0", pointerEvents: "none" });
		this.container.appendChild(this.labels.domElement);

		this.controls = new OrbitControls(this.camera, this.renderer.domElement);
		this.controls.target.set(1.5, 0, 0.5); // centre of the floor plan
		this.controls.maxPolarAngle = Math.PI / 2.2;
		this.controls.minDistance = 10;
		this.controls.maxDistance = 70;
		this.controls.enableDamping = true;

		this.hemi = new THREE.HemisphereLight(0xffffff, 0x8899aa, 1.6);
		this.scene.add(this.hemi);
		this.sun = new THREE.DirectionalLight(0xffffff, 1.4);
		this.sun.position.set(10, 25, 12);
		this.scene.add(this.sun);

		this._buildOffice();
		this.setNight(false);

		this.raycaster = new THREE.Raycaster();
		this.pointer = new THREE.Vector2();
		this.renderer.domElement.addEventListener("click", (e) => this._onClick(e));

		this._resize = () => this.resize();
		window.addEventListener("resize", this._resize);
		this._running = true;
		this.renderer.setAnimationLoop(() => this._tick());
	}

	// ------------------------------------------------------------------ building

	_box(w, h, d, color, x, y, z, parent = this.scene) {
		const m = new THREE.Mesh(new THREE.BoxGeometry(w, h, d), new THREE.MeshStandardMaterial({ color }));
		m.position.set(x, y, z);
		parent.add(m);
		return m;
	}

	_label(text, cls, pos) {
		const div = document.createElement("div");
		div.className = cls;
		div.textContent = text;
		const obj = new CSS2DObject(div);
		obj.position.copy(pos);
		this.scene.add(obj);
		return obj;
	}

	_buildOffice() {
		// Ground
		const ground = new THREE.Mesh(
			new THREE.PlaneGeometry(60, 50),
			new THREE.MeshStandardMaterial({ color: this.dark ? 0x2a2e35 : 0xcfd5dc })
		);
		ground.rotation.x = -Math.PI / 2;
		ground.position.y = -0.02;
		this.scene.add(ground);

		for (const [key, r] of Object.entries(ROOMS)) {
			const floor = new THREE.Mesh(
				new THREE.PlaneGeometry(r.w, r.d),
				new THREE.MeshStandardMaterial({ color: this.dark ? new THREE.Color(r.color).multiplyScalar(0.45) : r.color })
			);
			floor.rotation.x = -Math.PI / 2;
			floor.position.copy(roomCenter(r));
			this.scene.add(floor);
			// Low walls
			const wall = this.dark ? 0x4a505a : 0xb9c0c8;
			this._box(r.w, 0.6, 0.15, wall, r.x + r.w / 2, 0.3, r.z);
			this._box(r.w, 0.6, 0.15, wall, r.x + r.w / 2, 0.3, r.z + r.d);
			this._box(0.15, 0.6, r.d, wall, r.x, 0.3, r.z + r.d / 2);
			this._box(0.15, 0.6, r.d, wall, r.x + r.w, 0.3, r.z + r.d / 2);
			this._label(r.label, "aio-room-label", new THREE.Vector3(r.x + r.w / 2, 0.05, r.z + r.d - 0.6));
			ROOMS[key].center = roomCenter(r);
		}

		// Manager's office: one big desk
		const mo = ROOMS.manager_office;
		this._box(3, 0.8, 1.4, 0x8a6a4a, mo.center.x, 0.4, mo.center.z - 1);

		// Meeting table
		const mt = new THREE.Mesh(
			new THREE.CylinderGeometry(2, 2, 0.8, 32),
			new THREE.MeshStandardMaterial({ color: 0x9a8672 })
		);
		mt.position.set(ROOMS.meeting.center.x, 0.4, ROOMS.meeting.center.z);
		this.scene.add(mt);

		// Library shelves
		const lib = ROOMS.library;
		for (let i = 0; i < 4; i++) this._box(1.8, 2.2, 0.5, 0x7b5b3a, lib.x + 1.4 + i * 2.2, 1.1, lib.z + 0.6);

		// Break room sofa + coffee table
		const br = ROOMS.break_room;
		this._box(4, 0.6, 1, 0x5f8f6f, br.center.x, 0.3, br.z + br.d - 1);
		this._box(1.6, 0.4, 0.9, 0x9a8672, br.center.x, 0.2, br.center.z);

		// Beds
		const sl = ROOMS.sleep;
		for (let i = 0; i < 3; i++) this._box(1.4, 0.4, 2.6, 0xffffff, sl.x + 1.3 + i * 2.2, 0.2, sl.center.z);

		this.deskMeshes = [];
	}

	_deskPos(n) {
		const oo = ROOMS.open_office;
		const i = Math.max(0, n - 1);
		const col = i % DESK_COLS;
		const row = Math.floor(i / DESK_COLS);
		return new THREE.Vector3(oo.x + 2.5 + col * DESK_GAP_X, 0, oo.z + 2 + row * DESK_GAP_Z);
	}

	_ensureDesk(n) {
		if (this.deskMeshes[n]) return;
		const p = this._deskPos(n);
		const g = new THREE.Group();
		this._box(2.2, 0.75, 1, 0xc9b79c, 0, 0.375, 0, g);
		this._box(0.9, 0.55, 0.08, 0x222831, 0, 1.05, -0.25, g);
		const num = this._label(String(n), "aio-desk-number", new THREE.Vector3(p.x - 0.9, 0.9, p.z + 0.4));
		g.position.copy(p);
		this.scene.add(g);
		this.deskMeshes[n] = { g, num };
	}

	// ---------------------------------------------------------------- characters

	_makeCharacter(a) {
		const group = new THREE.Group();
		const mat = new THREE.MeshStandardMaterial({ color: a.color, transparent: true });
		const body = new THREE.Mesh(new THREE.CylinderGeometry(0.35, 0.4, 1.1, 20), mat);
		body.position.y = 0.55;
		const head = new THREE.Mesh(new THREE.SphereGeometry(0.32, 20, 16), mat);
		head.position.y = 1.4;
		group.add(body, head);

		const ring = new THREE.Mesh(
			new THREE.RingGeometry(0.55, 0.7, 32),
			new THREE.MeshBasicMaterial({ color: 0x2f6bff, side: THREE.DoubleSide })
		);
		ring.rotation.x = -Math.PI / 2;
		ring.position.y = 0.02;
		ring.visible = false;
		group.add(ring);

		const nameDiv = document.createElement("div");
		nameDiv.className = "aio-name";
		const label = new CSS2DObject(nameDiv);
		label.position.set(0, 2.0, 0);
		group.add(label);

		// CSS2D centres the element on its anchor; the wrapper's bottom padding lifts the bubble above the name tag.
		const bubbleWrap = document.createElement("div");
		bubbleWrap.className = "aio-bubble-wrap";
		const bubbleDiv = document.createElement("div");
		bubbleDiv.className = "aio-bubble";
		bubbleWrap.appendChild(bubbleDiv);
		const bubble = new CSS2DObject(bubbleWrap);
		bubble.position.set(0, 2.0, 0);
		group.add(bubble);

		group.userData.agent = a.name;
		body.userData.agent = a.name;
		head.userData.agent = a.name;
		this.scene.add(group);
		return { group, body, head, mat, ring, nameDiv, bubbleDiv, target: new THREE.Vector3(), data: a };
	}

	_slot(place, index, a) {
		const jitter = (k) => ((index * 7 + k * 3) % 5) * 0.25 - 0.5;
		switch (place) {
			case "desk": {
				this._ensureDesk(a.desk);
				return this._deskPos(a.desk).add(new THREE.Vector3(0, 0, 0.9));
			}
			case "meeting": {
				const c = ROOMS.meeting.center;
				const ang = (index / 8) * Math.PI * 2;
				return new THREE.Vector3(c.x + Math.cos(ang) * 2.8, 0, c.z + Math.sin(ang) * 2.8);
			}
			case "library": {
				const r = ROOMS.library;
				return new THREE.Vector3(r.x + 1.4 + (index % 4) * 2.2, 0, r.z + 2.2 + Math.floor(index / 4) * 1.4);
			}
			case "bed": {
				const r = ROOMS.sleep;
				return new THREE.Vector3(r.x + 1.3 + (index % 3) * 2.2, 0.45, r.z + r.d / 2 + Math.floor(index / 3) * 0.3);
			}
			case "break_room":
			default: {
				const r = ROOMS.break_room;
				return new THREE.Vector3(
					r.x + 1.2 + (index % 4) * 1.4 + jitter(1),
					0,
					r.z + 1.6 + Math.floor(index / 4) * 1.3 + jitter(2)
				);
			}
		}
	}

	update(state) {
		this.setNight(!!state.sleeping);
		const seen = new Set();
		const perPlace = {};
		for (const a of state.agents) {
			seen.add(a.name);
			let c = this.characters.get(a.name);
			if (!c) {
				c = this._makeCharacter(a);
				// Spawn at the door of the open office.
				c.group.position.set(ROOMS.open_office.x + 1, 0, ROOMS.open_office.z + ROOMS.open_office.d - 1);
				this.characters.set(a.name, c);
			}
			c.data = a;
			const idx = (perPlace[a.place] = (perPlace[a.place] ?? -1) + 1);
			c.target.copy(this._slot(a.place, idx, a));
			c.mat.color.set(a.state === "paused" ? 0x9aa0a6 : a.color);
			c.mat.opacity = a.state === "paused" ? 0.55 : 1;

			c.nameDiv.textContent = a.agent_name;
			c.nameDiv.classList.toggle("aio-selected", this.selected === a.name);
			let bubble = "";
			if (a.state === "sleeping") bubble = "Zzz…";
			else if (a.state === "paused") bubble = __("Paused");
			else if (a.current_task) {
				const t = a.current_task.title || "";
				bubble = (a.current_task.status === "Waiting Approval" ? "⏳ " : "") + (t.length > 42 ? t.slice(0, 40) + "…" : t);
			}
			c.bubbleDiv.textContent = bubble;
			c.bubbleDiv.parentElement.style.display = bubble ? "" : "none";
		}
		for (const [name, c] of this.characters) {
			if (!seen.has(name)) {
				this.scene.remove(c.group);
				this.characters.delete(name);
			}
		}
		this.select(this.selected && this.characters.has(this.selected) ? this.selected : null, false);
	}

	select(name, notify = true) {
		this.selected = name;
		for (const [n, c] of this.characters) {
			c.ring.visible = n === name;
			c.nameDiv.classList.toggle("aio-selected", n === name);
		}
		if (notify) this.onSelect(name);
	}

	setNight(night) {
		const bg = night ? (this.dark ? 0x0b0d14 : 0x1d2433) : this.dark ? 0x1b1e23 : 0xeef1f5;
		this.scene.background = new THREE.Color(bg);
		this.hemi.intensity = night ? 0.6 : 1.6;
		this.sun.intensity = night ? 0.25 : 1.4;
	}

	// ------------------------------------------------------------------- loop

	_tick() {
		const dt = Math.min(this.clock.getDelta(), 0.1);
		const t = this.clock.elapsedTime;
		for (const c of this.characters.values()) {
			const pos = c.group.position;
			const flat = new THREE.Vector3(c.target.x - pos.x, 0, c.target.z - pos.z);
			const dist = flat.length();
			const lying = c.data.state === "sleeping";
			if (dist > 0.05) {
				const step = Math.min(dist, WALK_SPEED * dt);
				pos.addScaledVector(flat.normalize(), step);
				pos.y = Math.abs(Math.sin(t * 10)) * 0.08; // walking bob
				c.group.rotation.set(0, Math.atan2(flat.x, flat.z), 0);
			} else {
				pos.y = lying ? c.target.y : c.data.state === "working" ? Math.sin(t * 3) * 0.03 : 0;
				c.group.rotation.x = lying ? -Math.PI / 2 : 0;
			}
		}
		this.controls.update();
		this.renderer.render(this.scene, this.camera);
		this.labels.render(this.scene, this.camera);
	}

	_onClick(e) {
		const rect = this.renderer.domElement.getBoundingClientRect();
		this.pointer.set(((e.clientX - rect.left) / rect.width) * 2 - 1, -((e.clientY - rect.top) / rect.height) * 2 + 1);
		this.raycaster.setFromCamera(this.pointer, this.camera);
		const meshes = [];
		for (const c of this.characters.values()) meshes.push(c.body, c.head);
		const hit = this.raycaster.intersectObjects(meshes, false)[0];
		this.select(hit ? hit.object.userData.agent : null);
	}

	resize() {
		const { clientWidth: w, clientHeight: h } = this.container;
		if (!w || !h) return;
		this.camera.aspect = w / h;
		this.camera.updateProjectionMatrix();
		this.renderer.setSize(w, h);
		this.labels.setSize(w, h);
	}

	destroy() {
		this.renderer.setAnimationLoop(null);
		window.removeEventListener("resize", this._resize);
		this.renderer.dispose();
		this.container.innerHTML = "";
	}
}
