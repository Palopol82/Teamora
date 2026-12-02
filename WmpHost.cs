using System;
using System.Windows.Forms;

namespace Teamora
{
    // Hosts the Windows Media Player ActiveX control without any generated interop assembly.
    public class WmpHost : AxHost
    {
        string _pendingUrl;

        public WmpHost() : base("6BF52A52-394A-11d3-B153-00C04F79FAA6") { }

        dynamic Ocx { get { try { return GetOcx(); } catch { return null; } } }

        protected override void OnHandleCreated(EventArgs e)
        {
            base.OnHandleCreated(e);
            var o = Ocx;
            if (o == null) return;
            try
            {
                o.uiMode = "none";
                o.stretchToFit = true;
                o.enableContextMenu = false;
                o.settings.autoStart = false;
                if (_pendingUrl != null) o.URL = _pendingUrl;
            }
            catch { }
        }

        public string Url
        {
            set
            {
                _pendingUrl = value;
                var o = Ocx;
                if (o != null) { try { o.settings.autoStart = false; o.URL = value; } catch { } }
            }
        }

        public void Play()  { var o = Ocx; if (o != null) try { o.controls.play(); } catch { } }
        public void Pause() { var o = Ocx; if (o != null) try { o.controls.pause(); } catch { } }

        public double Position
        {
            get { var o = Ocx; if (o == null) return 0; try { return (double)o.controls.currentPosition; } catch { return 0; } }
            set { var o = Ocx; if (o != null) try { o.controls.currentPosition = value; } catch { } }
        }

        public double Duration
        {
            get { var o = Ocx; if (o == null) return 0; try { return (double)o.currentMedia.duration; } catch { return 0; } }
        }
    }
}
