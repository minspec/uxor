<?php

declare(strict_types=1);

namespace App\Controller\Lab;

use App\Form\EditorFixtureType;
use App\Form\MarkdownFixtureType;
use Symfony\Bundle\FrameworkBundle\Controller\AbstractController;
use Symfony\Component\HttpFoundation\Request;
use Symfony\Component\HttpFoundation\Response;
use Symfony\Component\Routing\Attribute\Route;

/**
 * Rich-text Editor and MarkdownEditor Turbo lab scenarios under /lab/*.
 */
#[Route('/lab', options: ['uxor_security' => 'development-only'])]
final class LabRichTextController extends AbstractController
{
    #[Route('/editor-turbo/{page}', name: 'app_lab_editor_turbo', requirements: ['page' => 'one|two'], defaults: ['page' => 'one'], methods: ['GET', 'POST'])]
    public function editorTurbo(Request $request, string $page): Response
    {
        $form = $this->createForm(EditorFixtureType::class);
        $form->handleRequest($request);
        if ($form->isSubmitted() && $form->isValid()) {
            $request->getSession()->set('lab_editor_body', $form->get('body')->getData());

            return $this->redirectToRoute('app_lab_editor_turbo', ['page' => $page, 'saved' => 1], Response::HTTP_SEE_OTHER);
        }

        return $this->render('lab/editor_turbo.html.twig', [
            'page' => $page,
            'form' => $form,
            'load' => $request->query->getInt('load'),
            'step' => $request->query->getInt('step'),
            'saved' => $request->query->getBoolean('saved') ? $request->getSession()->get('lab_editor_body') : null,
            'description' => LabScenarios::ALL['editor-turbo'],
        ], new Response(null, $form->isSubmitted() ? 422 : 200));
    }

    #[Route('/markdown-turbo/{page}', name: 'app_lab_markdown_turbo', requirements: ['page' => 'one|two'], defaults: ['page' => 'one'], methods: ['GET', 'POST'])]
    public function markdownTurbo(Request $request, string $page): Response
    {
        $form = $this->createForm(MarkdownFixtureType::class);
        $form->handleRequest($request);
        if ($form->isSubmitted() && $form->isValid()) {
            $request->getSession()->set('lab_markdown_body', $form->get('body')->getData());

            return $this->redirectToRoute('app_lab_markdown_turbo', ['page' => $page, 'saved' => 1], Response::HTTP_SEE_OTHER);
        }

        return $this->render('lab/markdown_turbo.html.twig', [
            'page' => $page,
            'form' => $form,
            'load' => $request->query->getInt('load'),
            'step' => $request->query->getInt('step'),
            'saved' => $request->query->getBoolean('saved') ? $request->getSession()->get('lab_markdown_body') : null,
            'description' => LabScenarios::ALL['markdown-turbo'],
        ], new Response(null, $form->isSubmitted() ? 422 : 200));
    }
}
