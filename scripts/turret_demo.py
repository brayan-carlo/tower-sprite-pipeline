"""Render published package layers on a small game-scale clearing."""
import json
import math
import os
from pathlib import Path
import random
from tempfile import TemporaryDirectory

from PIL import GifImagePlugin, Image, ImageChops, ImageDraw, ImageOps

from turret_combat import CombatClock, DIRECTIONS
from turret_workflow import compose_actors, compose_tower, paint_ammo, paint_front


def clearing(size):
    width, height = size
    image = Image.new("RGBA", size)
    draw = ImageDraw.Draw(image)
    draw.rectangle((0, 0, width, height), fill="#233339")
    # Concentric bands of worn ground leave the central silhouette easy to read.
    for i in range(24):
        t = i / 23
        x = width * (0.66 - 0.36*t)
        y = height * (0.60 - 0.33*t)
        cx, cy = width/2, height*.59
        draw.ellipse((cx-x, cy-y, cx+x, cy+y), fill=(40+i//3,57+i//3,58+i//4))
    rng = random.Random(997)
    unit = max(1, width // 290)
    for _ in range(width * height // max(1, 180 * unit**2)):
        x, y = rng.randrange(width), rng.randrange(height)
        r, g, b, _ = image.getpixel((x,y))
        delta = rng.choice((-5, -3, 3, 6))
        color = tuple(v + delta for v in (r,g,b))
        draw.line((x, y, x + rng.randint(1,3)*unit, y), fill=color, width=unit)
        if delta == 6:
            draw.line((x, y, x-unit, y-2*unit), fill=color, width=unit)
    return image


def enemy_sprite(package):
    if package.spec.get("demo_enemy"):
        image = package.images[package.spec["demo_enemy"]]
        bounds = image.getchannel("A").getbbox()
        if not bounds:
            raise ValueError("demo_enemy está vacío")
        return image.crop(bounds)
    # A small hovering ember with a distinct ground contact.
    image = Image.new("RGBA", (19, 25))
    draw = ImageDraw.Draw(image)
    draw.ellipse((2, 21, 16, 24), fill=(15, 24, 27, 150))
    draw.polygon([(2, 12), (5, 8), (4, 2), (8, 5), (10, 0), (13, 7), (16, 4),
                  (16, 10), (18, 13), (16, 18), (10, 21), (4, 18)], fill="#402f3b")
    draw.polygon([(3, 12), (7, 8), (6, 5), (9, 7), (10, 3), (13, 10), (15, 8),
                  (16, 13), (14, 17), (9, 19), (5, 16)], fill="#de7155")
    draw.polygon([(5, 13), (7, 9), (11, 8), (13, 12), (10, 16), (7, 16)], fill="#ffba73")
    draw.rectangle((10, 11, 11, 13), fill="#fff0a9")
    height = max(8, round(package.spec["size"][1] * .20))
    return image.resize((round(height * 19/25), height), Image.Resampling.NEAREST)


def palette_for(package, background, enemy, tower_origin=(0, 0)):
    images = [background, enemy, *package.images.values()]
    edge = 64
    # Sample small marked details at their composited colours. A near-transparent
    # flame can occupy only a few pixels among hundreds of wooden mechanism poses.
    details = package.spec.get("ambient_review", [])
    if details:
        x, y = tower_origin
        w, h = package.spec["size"]
        field = background.crop((x, y, x+w, y+h)).convert("RGBA")
        initial = package.spec["initial_direction"]
        for layer in package.spec["ambient"]:
            boxes = [detail["moving"] for detail in details if detail["track"] == layer["id"]]
            if not boxes:
                continue
            count = len(layer["frames"])
            samples = min(8, count)
            for i in range(samples):
                t = (i*count//samples) * layer["frame_ms"]
                art = Image.alpha_composite(field, compose_tower(package, initial, "ready", t, t))
                for box in boxes:
                    images.append(art.crop(box).resize((edge, edge), Image.Resampling.NEAREST))
    cols = math.ceil(math.sqrt(len(images)))
    atlas = Image.new("RGB", (cols * edge, math.ceil(len(images)/cols)*edge), "#303e40")
    for i, original in enumerate(images):
        box = original.getbbox()
        if box:
            sprite = original.crop(box)
            sprite.thumbnail((edge, edge), Image.Resampling.NEAREST)
            atlas.paste(sprite, ((i%cols)*edge, (i//cols)*edge), sprite)
    return atlas.quantize(colors=256, method=Image.Quantize.MEDIANCUT)


def save_loop(path, frames, palette, scale=1):
    """Write changed rectangles incrementally, using one palette across the loop."""
    previous = None
    with path.open("xb") as stream:
        for image, duration in frames:
            if scale != 1:
                image = image.resize(tuple(max(1, round(n*scale)) for n in image.size), Image.Resampling.NEAREST)
            frame = image.convert("RGB").quantize(palette=palette, dither=Image.Dither.NONE)
            if previous is None:
                header, _ = GifImagePlugin.getheader(frame, info={"loop": 0, "optimize": False})
                stream.writelines(header)
                rect = (0, 0, frame.width, frame.height)
            else:
                rect = ImageChops.difference(frame.convert("RGB"), previous.convert("RGB")).getbbox() or (0,0,1,1)
            stream.writelines(GifImagePlugin.getdata(frame.crop(rect), offset=rect[:2], duration=duration,
                                                      disposal=1))
            previous = frame
        stream.write(b";")


def idle_timing(spec):
    """Keep authored clocks running and select a short wrap at adjacent poses."""
    direction = spec["initial_direction"]
    ready = spec["views"][direction]["ready"]
    ready_count = 1 if all(pose == ready[0] for pose in ready) else len(ready)
    channels = [("ready", ready_count, spec["timing_ms"]["ready"])]
    channels.extend((a["id"], len(a["frames"]), len(a["frames"])*a["frame_ms"]) for a in spec["ambient"])
    channels = [(name, n, period) for name, n, period in channels if n > 1]
    if not channels:
        return 1000, 50, []
    longest = max(period for _, _, period in channels)
    shortest_pose = min(period / n for _, n, period in channels)
    step = max(10, min(50, int(shortest_pose / 10)*10))
    first = math.ceil(3 * longest / step) * step

    def quality(length):
        skipped = 0
        largest_error = 0
        for _, n, period in channels:
            last = ((length-step) * n // period) % n
            skipped += min(last, n-1-last)
            error = abs(length - round(length/period)*period)
            largest_error = max(largest_error, error * n / period)
        return skipped, largest_error, length

    # Allow a few extra cycles for independent rhythms, whose exact common
    # period can be many minutes even when each channel loops in one second.
    limit = first + max(5000, 3 * longest)
    length = min(range(first, limit+1, step), key=quality)
    if quality(length)[0]:
        # A slower ornament and a faster articulated head can need a few more
        # seconds to meet at their seam. Stop at the first clean, short loop.
        for candidate in range(limit + step, limit + 30001, step):
            skipped, phase_error, _ = quality(candidate)
            if skipped == 0 and phase_error <= .5:
                length = candidate
                break
    summary = [{"id": name, "frames": n, "period_ms": period, "full_cycles": length // period,
                "last_frame": ((length-step)*n // period) % n,
                "wrap_offset_ms": length - round(length/period)*period} for name, n, period in channels]
    return length, step, summary


def overlap_pixels(tower_alpha, enemy_alpha, feet):
    left = round(feet[0] - enemy_alpha.width / 2)
    top = round(feet[1] - enemy_alpha.height + 1)
    window = tower_alpha.crop((left, top, left+enemy_alpha.width, top+enemy_alpha.height))
    return sum(ImageChops.multiply(window, enemy_alpha).histogram()[96:])


def publish(stage, destination, files):
    linked = []
    try:
        for name in files:
            os.link(stage/name, destination/name)
            linked.append(name)
    except OSError:
        for name in reversed(linked):
            path = destination / name
            try:
                if path.samefile(stage/name):
                    path.unlink()
            except FileNotFoundError:
                pass
        raise


def loaded_samples(spec, events, end):
    """Keep the last held pose when the release sector actually showed it before launch."""
    samples = set()
    entered_view = prepared = 0
    duration = spec["timing_ms"]["prepare"]
    for event in events:
        t = event["time_ms"]
        if event["event"] == "turn":
            entered_view = t
        elif event["event"] == "phase" and event["phase"] == "prepare":
            prepared = t
        elif event["event"] == "shot" and t < end:
            poses = spec["views"][event["direction"]]["prepare"]
            if poses[-1]["loaded"]:
                final_pose = prepared + math.ceil((len(poses)-1) * duration / len(poses))
                sample = max(t-30, final_pose, entered_view)
                if sample <= t-10 and round(sample/10) < round(t/10):
                    samples.add(sample)
    return samples


def export_demo(package, destination):
    spec = package.spec
    if spec.get("articulation_recipe"):
        from turret_articulation_review import require_authored_articulation
        require_authored_articulation(package, 1.0)
    if "occlusion_review" in spec:
        from turret_depth_review import require_authored_occlusion
        require_authored_occlusion(package)
    files = ("reposo.gif", "combate.gif", "recorrido.json")
    if "ambient_review" in spec:
        files += ("ambiente.json",)
    destination.mkdir(parents=True, exist_ok=True)
    if any((destination / name).exists() for name in files):
        raise FileExistsError(f"Ya existe una salida de demo en {destination}")
    w, h = spec["size"]
    gx, gy = spec["ground"]
    rx, ry = max(w*.76, 16), max(h*.43, 12)
    north_socket = spec["views"]["n"]["release"][0]["socket"]
    rear_radius = max(ry, gy - north_socket[1] + h*.13)
    enemy = enemy_sprite(package)
    enemy_alpha = enemy.getchannel("A")
    tower_alpha = compose_tower(package, spec["initial_direction"], "ready", 0, 0).getchannel("A")

    def crossing_scale(dx, dy):
        # Approach the silhouette just far enough to see real foreground/background
        # occlusion. The angles stay unchanged, even for a very tall tower.
        threshold = max(2, sum(enemy_alpha.histogram()[96:]) * .38)
        best_scale, best_overlap = 1, 0
        for percent in range(100, 7, -2):
            scale = percent / 100
            overlap = overlap_pixels(tower_alpha, enemy_alpha, (gx+dx*scale, gy+dy*scale))
            if overlap >= threshold:
                return scale
            if overlap > best_overlap:
                best_scale, best_overlap = scale, overlap
        return best_scale

    diagonal = 1 / math.sqrt(1/rx**2 + 1/rear_radius**2)
    rear_crossing = crossing_scale(-diagonal, -diagonal)
    front_crossing = crossing_scale(0, ry)
    left = math.ceil(max(0, rx + enemy.width/2 - gx) + w*.08)
    top = math.ceil(max(0, rear_radius + enemy.height - gy) + h*.06)
    right = math.ceil(max(0, rx + enemy.width/2 - (w-gx)) + w*.08)
    bottom = math.ceil(max(0, ry - (h-gy)) + h*.10)
    field_size = (left+w+right, top+h+bottom)
    if spec.get("demo_ground"):
        field = ImageOps.fit(package.images[spec["demo_ground"]], field_size, Image.Resampling.LANCZOS)
    else:
        field = clearing(field_size)
    palette = palette_for(package, field, enemy, (left, top))
    clock = CombatClock(spec)
    # Each leg spans 360 degrees. A cosine velocity eases the reversal.
    cycle = sum(spec["timing_ms"].values())
    end = max(1, round(12000 / cycle)) * cycle
    leg = end / 2
    initial = DIRECTIONS.index(clock.direction)*math.pi/4
    start_radius = rear_radius if math.sin(initial) < 0 else ry
    start = math.atan2(math.sin(initial)/start_radius, math.cos(initial)/rx)

    def path(t):
        progress = (1 - math.cos(math.pi*t/leg))/2
        angle = start + progress*math.tau
        sine = math.sin(angle)
        dx, dy = rx*math.cos(angle), (rear_radius if sine < 0 else ry)*sine
        bearing = math.atan2(dy, dx)
        rear = max(0, math.cos(bearing - 5 * math.pi/4)) ** 12
        front = max(0, math.sin(bearing)) ** 4
        radius = 1 - (1 - rear_crossing)*rear - (1 - front_crossing)*front
        return gx + dx*radius, gy + dy*radius

    frames = []
    cadence = 50
    planner = CombatClock(spec).advance(end, path)
    releases = {shot.started for shot in planner.shots if shot.started < end}
    # Preserve the exact release pose/socket in the exported GIF. Replace nearby
    # samples so the first flight frame isn't a nearly invisible 10 ms flash.
    launches = {s+dt for s in releases for dt in (0,30,60,90) if s+dt < end}
    milestones = launches | loaded_samples(spec, planner.events, end)
    times = {t for t in range(0, end, cadence) if all(abs(t-s) >= 25 for s in milestones)}
    times = sorted({0, *times, *milestones})
    combat_scale = min(3, 610/field.width, 510/field.height)

    def combat_frames():
        for t, next_time in zip(times, times[1:] + [end]):
            clock.advance(t, path)
            duration = max(10, (round(next_time/10) - round(t/10)) * 10)
            target = path(t)
            feet = (left+target[0], top+target[1])
            frame = field.copy()
            tower = compose_tower(package, clock.direction, clock.phase, clock.elapsed, t, include_front=False)
            flying = []
            planes = {"back": [], "front": []}
            for number, shot in enumerate(clock.shots, 1):
                if shot.active(t):
                    x, y = shot.position(t)
                    angle, scale = shot.appearance(t)
                    plane = "front" if y >= gy and t > shot.started else "back"
                    planes[plane].append(((left+x, top+y), angle, scale))
                    flying.append({"number": number, "position": [round(x, 3), round(y, 3)],
                                   "angle": angle, "scale": scale, "plane": plane})

            def paint_flight_and_parapet():
                for pose in planes["back"]:
                    paint_ammo(frame, package, *pose)
                paint_front(frame, package, t, (left, top), direction=clock.direction)
                for pose in planes["front"]:
                    paint_ammo(frame, package, *pose)

            compose_actors(frame, tower, (left, top), top+gy, enemy, feet, paint_flight_and_parapet)
            paint_front(tower, package, t, direction=clock.direction)
            frames.append({"time_ms": t, "gif_duration_ms": duration, "target": [round(v, 3) for v in target],
                           "direction": clock.direction, "phase": clock.phase, "phase_ms": clock.elapsed,
                           "overlap_pixels": overlap_pixels(tower.getchannel("A"), enemy_alpha, target),
                           "depth": "front" if target[1] >= gy else "back", "flight": flying})
            yield frame, duration
        clock.advance(end-1, path)

    direction = spec["initial_direction"]
    idle_length, idle_step, idle_clocks = idle_timing(spec)
    idle_field = field.crop((left, top, left+w, top+h))

    def idle_frames():
        for t in range(0, idle_length, idle_step):
            frame = idle_field.copy()
            frame.alpha_composite(compose_tower(package, direction, "ready", t, t))
            yield frame, idle_step

    trace = {"schema": "tower_turret_demo_v1", "turret": spec["id"], "origin_space": "package_pixels",
             "ground": spec["ground"], "pivot": spec["pivot"], "frame_ms": cadence,
             "tower_origin_on_canvas": [left, top], "combat_display_scale": combat_scale,
             "combat_wrap": {"direction": planner.direction, "phase": planner.phase, "phase_ms": planner.elapsed},
             "idle_duration_ms": idle_length, "idle_frame_ms": idle_step, "idle_clocks": idle_clocks,
             "leg_ms": leg,
             "frames": frames, "events": clock.events}
    if "ambient_review" in spec:
        trace["combat_canvas_size"] = list(field_size)
    with TemporaryDirectory(dir=destination) as temporary:
        stage = Path(temporary)
        save_loop(stage/files[0], idle_frames(), palette, min(3, 400/max(w,h)))
        save_loop(stage/files[1], combat_frames(), palette, combat_scale)
        (stage/files[2]).write_text(json.dumps(trace, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        if "ambient_review" in spec:
            from turret_ambient_review import review_ambient
            report = review_ambient(package, stage)
            if not report["passed"]:
                raise ValueError("El ambiente no pasó la revisión de los GIF.\n" + "\n".join(report["reasons"]))
            (stage/"ambiente.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n",
                                               encoding="utf-8")
        publish(stage, destination, files)
    return destination
