export interface Template {
  id: string;
  title: string;
  blurb: string;
  prompt: string;
}

/** Starting points, so nobody faces a blank box. Each prompt is a complete, buildable brief. */
export const TEMPLATES: Template[] = [
  {
    id: 'todo',
    title: 'To-do app',
    blurb: 'Add, tick off and delete tasks. Saved in the browser.',
    prompt:
      'A single-page to-do app. Add tasks, mark them done, delete them, and filter by all/active/done. Tasks are saved in the browser (localStorage). Clean, modern look, works by opening index.html.',
  },
  {
    id: 'portfolio',
    title: 'Portfolio page',
    blurb: 'A personal site with projects and a contact section.',
    prompt:
      'A personal portfolio website: hero with name and one-line bio, a projects grid with 4 sample projects, an about section, and a contact form (no backend; show a thank-you message). Responsive and accessible, plain HTML/CSS/JS.',
  },
  {
    id: 'notes',
    title: 'Markdown notes',
    blurb: 'Write notes with a live preview, saved locally.',
    prompt:
      'A markdown notes app: a list of notes on the left, an editor and live rendered preview on the right, create and delete notes, everything saved in localStorage. No external libraries; write a small markdown renderer for headings, bold, italics, lists and links.',
  },
  {
    id: 'expense',
    title: 'Expense tracker',
    blurb: 'Log spending, see totals by category.',
    prompt:
      'An expense tracker: add expenses with amount, category, date and note; list them with delete; show the total and a per-category breakdown as a simple bar chart drawn with SVG. Saved in localStorage; export to CSV.',
  },
  {
    id: 'landing',
    title: 'Product landing page',
    blurb: 'A marketing page with pricing and sign-up.',
    prompt:
      'A landing page for a fictional product called "Orbit", a habit tracker: hero, three feature cards, pricing with three tiers, FAQ accordion, and an email sign-up form (front end only). Modern, responsive, dark mode friendly.',
  },
  {
    id: 'quiz',
    title: 'Quiz game',
    blurb: 'Multiple-choice questions with a score.',
    prompt:
      'A multiple-choice quiz game with 10 general-knowledge questions, a progress bar, immediate right/wrong feedback, a final score screen with a retry button, and the best score saved in localStorage.',
  },
  {
    id: 'api',
    title: 'REST API (Python)',
    blurb: 'A small API with tests.',
    prompt:
      'A small REST API in Python using only the standard library (http.server) for a bookmarks service: create, list, get and delete bookmarks stored in a JSON file, input validation, and unittest tests that run with "python -m unittest". Include a README with example curl commands.',
  },
  {
    id: 'dashboard',
    title: 'Data dashboard',
    blurb: 'Charts from a sample dataset.',
    prompt:
      'A data dashboard page: embed a small sample sales dataset (12 months, 3 products) as JSON, and draw a line chart, a bar chart and summary cards with SVG or canvas (no libraries). Add a product filter and a dark/light toggle.',
  },
];
