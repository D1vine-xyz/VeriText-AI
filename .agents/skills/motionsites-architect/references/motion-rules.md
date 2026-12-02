# Motion Engineering Rules

## 1. Tech Stack khóa cứng
- **Framework:** Next.js hoặc Vite + React + TypeScript + Tailwind CSS.
- **Smooth Scroll:** `lenis` (`lerp: 0.075`, `smoothWheel: true`), đồng bộ trực tiếp vào `gsap.ticker.add()` và đặt `gsap.ticker.lagSmoothing(0)`.
- **Scroll & Timeline:** `gsap` + `@gsap/react` (`useGSAP` hook với `scope` để tự dọn dẹp). Cấm dùng `useEffect` viết GSAP trần không cleanup.
- **UI Micro-interaction:** `motion/react` chỉ dùng cho Overlay bung mở, nút từ tính, đổi trạng thái kết quả (`AnimatePresence`), và lò xo (`spring`).
- **3D (nếu chọn):** `three` (thuần hoặc `@react-three/fiber`) với giới hạn `dpr` tối đa `Math.min(window.devicePixelRatio, 2)`.

## 2. Đường cong gia tốc (Easing)
- Cấm dùng `power1.inOut` hoặc CSS `ease-in-out` mặc định.
- **Trồi chữ & Mở màn:** `power4.out` (GSAP) hoặc `[0.16, 1, 0.3, 1]` (Motion).
- **Kéo rèm chuyển cảnh (Preloader / Clip-path):** `power4.inOut`.
- **Tương tác UI (Modal / Verdict):** `{ type: "spring", stiffness: 320, damping: 30 }`.

## 3. Bộ 5 kỹ thuật chuyển động cốt lõi
1. **Cinematic Preloader:** Màn đen đếm `00 -> 100` (1.0s–1.2s) rồi vén lên bằng `clip-path: inset(0 0 100% 0)`, Hero phía sau zoom ngược từ `scale(1.1)` về `1`.
2. **Masked Line Reveal:** Bọc từng dòng chữ trong khung `overflow-hidden`, đẩy từ `yPercent: 110` lên `0` với `stagger: 0.07`.
3. **Clip-Path Cinema Expand:** Dùng `ScrollTrigger` (`pin: true`, `scrub: 1`) phóng khung hình nhỏ ở giữa ra tràn 100% màn hình bằng `clip-path`.
4. **Sticky Stacking Cards:** Các section `90vh` dùng `position: sticky; top: 5vh`, khi thẻ sau trượt đè lên thì thẻ trước thu về `scale(0.92)` và giảm sáng `brightness(0.45)`.
5. **Video-to-Canvas Scrubbing:** Khi dùng video tua theo thanh cuộn, KHÔNG tua trực tiếp thẻ `<video>`. Dùng lệnh FFmpeg tách thành 90–120 ảnh `.webp` nhẹ rồi vẽ lên `<canvas>` theo `progress`:
   ```bash
   ffmpeg -i hero.mp4 -vf "fps=24,scale=1920:-1" -c:v libwebp -quality 80 public/frames/frame_%03d.webp