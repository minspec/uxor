<?php

declare(strict_types=1);

namespace App\Controller\Lab;

use App\Form\UploadFixtureType;
use Symfony\Bundle\FrameworkBundle\Controller\AbstractController;
use Symfony\Component\HttpFoundation\File\UploadedFile;
use Symfony\Component\HttpFoundation\Request;
use Symfony\Component\HttpFoundation\Response;
use Symfony\Component\Routing\Attribute\Route;
use Symfony\Component\Validator\Constraints as Assert;
use Symfony\Component\Validator\Validator\ValidatorInterface;
use Symfony\UX\Turbo\TurboBundle;

/**
 * Dropzone Turbo, Stream, Form, and Events lab scenarios under /lab/*.
 */
#[Route('/lab', options: ['uxor_security' => 'development-only'])]
final class LabDropzoneController extends AbstractController
{
    #[Route('/dropzone-turbo/{page}', name: 'app_lab_dropzone_turbo', requirements: ['page' => 'one|two'], defaults: ['page' => 'one'], methods: ['GET', 'POST'])]
    public function dropzoneTurbo(Request $request, ValidatorInterface $validator, string $page): Response
    {
        $error = null;
        if ($request->isMethod('POST')) {
            $file = $request->files->get('framed');
            $violations = $validator->validate($file, [new Assert\NotNull(message: 'Choose an image.'), new Assert\Image(maxSize: '1M')]);
            if (0 === \count($violations) && $file instanceof UploadedFile) {
                return $this->redirectToRoute('app_lab_dropzone_turbo', ['page' => $page, 'framed' => $file->getClientOriginalName()], Response::HTTP_SEE_OTHER);
            }
            $error = (string) $violations[0]?->getMessage();
        }

        return $this->render('lab/dropzone_turbo.html.twig', [
            'page' => $page,
            'load' => $request->query->getInt('load'),
            'zones' => max(0, min(20, $request->query->getInt('zones'))),
            'get' => $request->query->getBoolean('get'),
            'framed' => $request->query->getString('framed'),
            'error' => $error,
            'description' => LabScenarios::ALL['dropzone-turbo'],
        ], new Response(null, null === $error ? 200 : 422));
    }

    #[Route('/dropzone-stream', name: 'app_lab_dropzone_stream', methods: ['GET', 'POST'])]
    public function dropzoneStream(Request $request): Response
    {
        if ($request->isMethod('POST')) {
            $request->setRequestFormat(TurboBundle::STREAM_FORMAT);

            return $this->render('lab/dropzone_stream.stream.html.twig', [
                'action' => 'update' === $request->request->get('action') ? 'update' : 'replace',
            ]);
        }

        return $this->render('lab/dropzone_stream.html.twig', ['description' => LabScenarios::ALL['dropzone-stream']]);
    }

    #[Route('/dropzone-form', name: 'app_lab_dropzone_form', methods: ['GET', 'POST'])]
    public function dropzoneForm(Request $request): Response
    {
        $form = $this->createForm(UploadFixtureType::class);
        $form->handleRequest($request);
        if ($form->isSubmitted() && $form->isValid()) {
            $photo = $form->get('photo')->getData();
            $rawAttachments = $form->get('attachments')->getData();
            $attachments = \is_array($rawAttachments)
                ? array_values(array_filter($rawAttachments, static fn (mixed $file): bool => $file instanceof UploadedFile))
                : [];
            $attachmentNames = array_map(static fn (UploadedFile $file): string => $file->getClientOriginalName(), $attachments);

            return $this->redirectToRoute('app_lab_dropzone_form', [
                'submitted' => \sprintf(
                    'photo=%s; attachments=%s',
                    $photo instanceof UploadedFile ? $photo->getClientOriginalName() : '',
                    implode(',', $attachmentNames),
                ),
            ], Response::HTTP_SEE_OTHER);
        }

        return $this->render('lab/dropzone_form.html.twig', [
            'form' => $form,
            'submitted' => $request->query->getString('submitted'),
            'description' => LabScenarios::ALL['dropzone-form'],
        ], new Response(null, $form->isSubmitted() ? 422 : 200));
    }

    #[Route('/dropzone-events', name: 'app_lab_dropzone_events')]
    public function dropzoneEvents(): Response
    {
        return $this->render('lab/dropzone_events.html.twig', ['description' => LabScenarios::ALL['dropzone-events']]);
    }
}
