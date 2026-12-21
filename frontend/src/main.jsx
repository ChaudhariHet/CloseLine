import React from 'react';
import ReactDOM from 'react-dom/client';
import './index.css';
import App from './App.jsx';

const root = ReactDOM.createRoot(document.getElementById('root'));

if (import.meta.env.DEV && window.location.search.includes('showcase=1')) {
  import('./Stage1Showcase.jsx').then(({ default: Stage1Showcase }) => {
    root.render(<Stage1Showcase />);
  });
} else {
  root.render(<App />);
}
