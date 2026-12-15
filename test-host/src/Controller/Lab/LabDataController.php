<?php

declare(strict_types=1);

namespace App\Controller\Lab;

use App\DataTable\OrdersTable;
use Symfony\Bundle\FrameworkBundle\Controller\AbstractController;
use Symfony\Component\HttpFoundation\Request;
use Symfony\Component\HttpFoundation\Response;
use Symfony\Component\Routing\Attribute\Route;
use Symfony\UX\Turbo\TurboBundle;

/**
 * DataTable, Chart, Calendar, and DatePicker lab scenarios under /lab/*.
 */
#[Route('/lab', options: ['uxor_security' => 'development-only'])]
final class LabDataController extends AbstractController
{
    #[Route('/data-table-frame', name: 'app_lab_data_table_frame')]
    public function dataTableFrame(Request $request, OrdersTable $orders): Response
    {
        return $this->render('lab/data_table_frame.html.twig', [
            'table' => $orders->handleRequest($request),
            'description' => LabScenarios::ALL['data-table-frame'],
        ]);
    }

    #[Route('/data-table-live', name: 'app_lab_data_table_live', methods: ['GET', 'POST'])]
    public function dataTableLive(Request $request): Response
    {
        if ($request->isMethod('POST')) {
            $request->setRequestFormat(TurboBundle::STREAM_FORMAT);

            return $this->render('lab/data_table_live.stream.html.twig', [
                'action' => 'update' === $request->request->get('action') ? 'update' : 'replace',
            ]);
        }

        return $this->render('lab/data_table_live.html.twig', [
            'description' => LabScenarios::ALL['data-table-live'],
            'load' => $request->query->getInt('load'),
        ]);
    }

    #[Route('/data-table-live-frame', name: 'app_lab_data_table_live_frame')]
    public function dataTableLiveFrame(Request $request): Response
    {
        return $this->render('lab/data_table_live_frame.html.twig', [
            'description' => LabScenarios::ALL['data-table-live-frame'],
            'load' => $request->query->getInt('load'),
        ]);
    }

    #[Route('/data-table-live-permanent/{page}', name: 'app_lab_data_table_live_permanent', requirements: ['page' => 'one|two'], defaults: ['page' => 'one'])]
    public function dataTableLivePermanent(string $page): Response
    {
        return $this->render('lab/data_table_live_permanent.html.twig', ['page' => $page, 'description' => LabScenarios::ALL['data-table-live-permanent']]);
    }

    #[Route('/data-table-live-stream', name: 'app_lab_data_table_live_stream', methods: ['GET', 'POST'])]
    public function dataTableLiveStream(Request $request): Response
    {
        if ($request->isMethod('POST')) {
            $request->setRequestFormat(TurboBundle::STREAM_FORMAT);

            return $this->render('lab/data_table_live_stream.stream.html.twig', [
                'action' => 'update' === $request->request->get('action') ? 'update' : 'replace',
            ]);
        }

        return $this->render('lab/data_table_live_stream.html.twig', ['description' => LabScenarios::ALL['data-table-live-stream']]);
    }

    #[Route('/chart-turbo/{page}', name: 'app_lab_chart_turbo', requirements: ['page' => 'one|two'], defaults: ['page' => 'one'])]
    public function chartTurbo(Request $request, string $page): Response
    {
        return $this->render('lab/chart_turbo.html.twig', [
            'page' => $page,
            'load' => $request->query->getInt('load'),
            'description' => LabScenarios::ALL['chart-turbo'],
        ]);
    }

    #[Route('/chart-points', name: 'app_lab_chart_points')]
    public function chartPoints(): Response
    {
        return $this->render('lab/chart_points.html.twig', ['description' => LabScenarios::ALL['chart-points']]);
    }

    #[Route('/chart-stream', name: 'app_lab_chart_stream', methods: ['GET', 'POST'])]
    public function chartStream(Request $request): Response
    {
        if ($request->isMethod('POST')) {
            $request->setRequestFormat(TurboBundle::STREAM_FORMAT);

            return $this->render('lab/chart_stream.stream.html.twig', [
                'action' => 'update' === $request->request->get('action') ? 'update' : 'replace',
            ]);
        }

        return $this->render('lab/chart_stream.html.twig', ['description' => LabScenarios::ALL['chart-stream']]);
    }

    #[Route('/calendar-turbo/{page}', name: 'app_lab_calendar_turbo', requirements: ['page' => 'one|two'], defaults: ['page' => 'one'])]
    public function calendarTurbo(Request $request, string $page): Response
    {
        $stay = $request->query->all('stay');
        $dates = $request->query->all('dates');

        return $this->render('lab/calendar_turbo.html.twig', [
            'page' => $page,
            'load' => $request->query->getInt('load'),
            'submitted' => $request->query->has('day') ? [
                'day' => $request->query->getString('day'),
                'stay' => implode('..', array_map('strval', [$stay['from'] ?? '', $stay['to'] ?? ''])),
                'dates' => implode(',', array_map('strval', $dates)),
            ] : null,
            'description' => LabScenarios::ALL['calendar-turbo'],
        ]);
    }

    #[Route('/date-picker-turbo/{page}', name: 'app_lab_date_picker_turbo', requirements: ['page' => 'one|two'], defaults: ['page' => 'one'])]
    public function datePickerTurbo(Request $request, string $page): Response
    {
        return $this->render('lab/date_picker_turbo.html.twig', [
            'page' => $page,
            'load' => $request->query->getInt('load'),
            'step' => $request->query->getInt('step'),
            'submitted' => $request->query->has('due') ? $request->query->getString('due') : null,
            'description' => LabScenarios::ALL['date-picker-turbo'],
        ]);
    }
}
