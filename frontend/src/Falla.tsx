// Si algo de la interfaz falla (11/12/2026: «runtime error» en el celular), en vez de una pantalla en blanco se muestra
// un aviso con «Volver a la app» (recarga y conserva todo lo guardado) e «Intentar de nuevo» (sin recargar).
import { Component, type ReactNode } from "react";

interface Estado { error: Error | null }

export default class Falla extends Component<{ children: ReactNode }, Estado> {
  state: Estado = { error: null };

  static getDerivedStateFromError(error: Error): Estado {
    return { error };
  }

  componentDidCatch(error: Error) {
    try {
      localStorage.setItem("prospector-rmi:ultimo-error", JSON.stringify({ t: new Date().toISOString(), m: String(error?.stack || error).slice(0, 2000) }));
    } catch { /* sin almacenamiento */ }
  }

  render() {
    const e = this.state.error;
    if (!e) return this.props.children;
    return (
      <div className="falla-app">
        <div>
          <h2>Algo falló en la pantalla</h2>
          <p>Tus análisis, carpetas y cuadrículas siguen guardados. Si el servidor estaba despertando, espera unos segundos y vuelve.</p>
          <button onClick={() => window.location.reload()}>Volver a la app</button>
          <button className="sec" onClick={() => this.setState({ error: null })}>Intentar de nuevo</button>
          <pre>{String(e.message || e)}</pre>
        </div>
      </div>
    );
  }
}
