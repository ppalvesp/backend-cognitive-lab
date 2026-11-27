import { AppShell } from "@/components/layout/AppShell";
import { StudyCalendarView } from "@/components/calendar/StudyCalendarView";

export default function CalendarPage() {
  return (
    <AppShell>
      <div className="space-y-8">
        <div className="space-y-2">
          <p className="text-xs font-medium text-accent">Calendário de estudo</p>
          <h1 className="text-2xl font-semibold tracking-tight text-slate-50 sm:text-3xl">
            Constância, horas estudadas e metas
          </h1>
          <p className="max-w-2xl text-sm leading-relaxed text-slate-400">
            Acompanhe os dias em que você estudou, quantas horas dedicou em cada
            dia e compare seu ritmo com as recomendações diárias, semanais,
            mensais e anuais para o seu nível.
          </p>
        </div>

        <StudyCalendarView />
      </div>
    </AppShell>
  );
}
