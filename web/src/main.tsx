import React from "react";
import ReactDOM from "react-dom/client";
import "./i18n";
import "./styles/rhine.css";
import App from "./App";
import { ErrorBoundary } from "./components/ui/ErrorBoundary";

ReactDOM.createRoot(document.getElementById("root")!).render(
  <React.StrictMode>
    <ErrorBoundary>
      <App />
    </ErrorBoundary>
  </React.StrictMode>
);
