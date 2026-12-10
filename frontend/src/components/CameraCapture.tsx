import { Camera, X } from "lucide-react";
import { useEffect, useRef, useState } from "react";

/** Desktop camera (getUserMedia). Mobile uses <input capture="environment"> instead. */
export default function CameraCapture({ onCapture, onClose }: { onCapture: (f: File) => void; onClose: () => void }) {
  const video = useRef<HTMLVideoElement>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let stream: MediaStream | null = null;
    navigator.mediaDevices
      .getUserMedia({ video: { facingMode: "environment" }, audio: false })
      .then((s) => {
        stream = s;
        if (video.current) video.current.srcObject = s;
      })
      .catch(() => setError("Camera not available. Allow camera access or upload a photo instead."));
    return () => stream?.getTracks().forEach((t) => t.stop());
  }, []);

  const snap = () => {
    const v = video.current;
    if (!v || !v.videoWidth) return;
    const c = document.createElement("canvas");
    c.width = v.videoWidth;
    c.height = v.videoHeight;
    c.getContext("2d")!.drawImage(v, 0, 0);
    c.toBlob((b) => {
      if (b) onCapture(new File([b], `photo-${Date.now()}.jpg`, { type: "image/jpeg" }));
    }, "image/jpeg", 0.9);
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-navy/50 p-4" role="dialog" aria-modal>
      <div className="card w-full max-w-lg overflow-hidden">
        <div className="flex items-center justify-between px-5 py-3">
          <p className="font-semibold">Take a photo of the damage</p>
          <button className="btn-ghost" onClick={onClose} aria-label="Close"><X className="h-5 w-5" /></button>
        </div>
        {error ? (
          <p className="px-5 pb-6 text-sm text-navy-soft">{error}</p>
        ) : (
          <>
            <video ref={video} autoPlay playsInline muted className="aspect-video w-full bg-black object-cover" />
            <div className="flex justify-center p-4">
              <button className="btn-primary" onClick={snap}><Camera className="h-5 w-5" /> Capture</button>
            </div>
          </>
        )}
      </div>
    </div>
  );
}
