import { QueryCache, QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { createBrowserRouter, Link, Navigate, useLocation } from "react-router";
import { RouterProvider } from "react-router/dom";
import { ApiError } from "./api/client";
import { keys } from "./api/hooks";
import { Layout, RequireAuth } from "./components/Layout";
import { BrandSync } from "./lib/brand";
import { LangProvider, useT } from "./lib/lang";
import { ThemeProvider } from "./lib/theme";
import { AccountPage } from "./pages/AccountPage";
import { HomePage } from "./pages/HomePage";
import { LoginPage } from "./pages/LoginPage";
import { ForgotPasswordPage, SetPasswordPage } from "./pages/PasswordPages";
import { ExamsPage } from "./pages/ExamsPage";
import { FlashcardsPage } from "./pages/FlashcardsPage";
import { QuestionPage } from "./pages/QuestionPage";
import { StudyPage } from "./pages/StudyPage";
import { TeachingBrandPage } from "./pages/TeachingBrandPage";
import { TeachingDeckPage, TeachingPage, TeachingStudentsPage } from "./pages/TeachingPage";
import { MaterialReaderPage, MaterialsPage } from "./pages/MaterialsPage";
import { TeachingMaterialPage, TeachingMaterialsPage } from "./pages/TeachingMaterialsPage";
import "./styles.css";

const queryClient = new QueryClient({
  // a 401 anywhere means the session ended: forget the user, RequireAuth sends them to /login
  queryCache: new QueryCache({
    onError: (error) => {
      if (error instanceof ApiError && error.status === 401) queryClient.setQueryData(keys.me, null);
    },
  }),
  defaultOptions: {
    queries: {
      refetchOnWindowFocus: false,
      retry: (count, error) => !(error instanceof ApiError && error.status < 500) && count < 2,
    },
  },
});

const router = createBrowserRouter([
  { path: "/login", element: <LoginPage /> },
  { path: "/forgot-password", element: <ForgotPasswordPage /> },
  { path: "/set-password/:uid/:token", element: <SetPasswordPage /> },
  {
    element: <RequireAuth />,
    children: [
      {
        element: <Layout />,
        children: [
          { index: true, element: <HomePage /> },
          { path: "account", element: <AccountPage /> },
          { path: "exams", element: <ExamsPage /> },
          { path: "flashcards", element: <FlashcardsPage /> },
          { path: "questions", element: <OldQuestionsLink /> },
          { path: "questions/:uid", element: <QuestionPage /> },
          { path: "study/:sessionId", element: <StudyPage /> },
          { path: "teaching", element: <TeachingPage /> },
          { path: "teaching/students", element: <TeachingStudentsPage /> },
          { path: "teaching/brand", element: <TeachingBrandPage /> },
          { path: "teaching/materials", element: <TeachingMaterialsPage /> },
          { path: "teaching/materials/:materialId", element: <TeachingMaterialPage /> },
          { path: "materials", element: <MaterialsPage /> },
          { path: "materials/:materialId/:chapter?", element: <MaterialReaderPage /> },
          { path: "teaching/:deckId", element: <TeachingDeckPage /> },
        ],
      },
    ],
  },
  {
    path: "*",
    element: <NotFound />,
  },
]);

function NotFound() {
  const t = useT().common;
  return (
    <p className="center">
      {t.notFound} <Link to="/">{t.goHome}</Link>
    </p>
  );
}

/** /questions was the only list before the Exams and Flashcards sections: keep old links (and their filters). */
function OldQuestionsLink() {
  const { search } = useLocation();
  return <Navigate to={`/exams${search}`} replace />;
}

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <QueryClientProvider client={queryClient}>
      <BrandSync />
      <ThemeProvider>
        <LangProvider>
          <RouterProvider router={router} />
        </LangProvider>
      </ThemeProvider>
    </QueryClientProvider>
  </StrictMode>,
);
