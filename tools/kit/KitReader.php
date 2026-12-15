<?php

namespace UXor\Kit;

use Symfony\Component\Filesystem\Filesystem;
use Symfony\Component\Filesystem\Path;
use Symfony\UX\Toolkit\Kit\Kit;
use Symfony\UX\Toolkit\Kit\KitFactory;
use Symfony\UX\Toolkit\Kit\KitManifest;
use Symfony\UX\Toolkit\Kit\KitSynchronizer;
use Symfony\UX\Toolkit\Recipe\Recipe;
use Symfony\UX\Toolkit\Recipe\RecipeSynchronizer;

/**
 * Loads the same kit manifest, recipes and README example IDs for the website and example runtime.
 */
final class KitReader
{
    private ?Kit $kit = null;
    private ?KitManifest $manifest = null;

    public function __construct(
        private readonly string $kitDir,
    ) {
    }

    public function getKit(): Kit
    {
        if (null === $this->kit) {
            $filesystem = new Filesystem();
            $factory = new KitFactory($filesystem, new KitSynchronizer($filesystem, new RecipeSynchronizer()));
            $this->kit = $factory->createKitFromAbsolutePath(Path::canonicalize($this->kitDir));
        }

        return $this->kit;
    }

    /**
     * Read the kit name and repository without loading all recipes.
     */
    public function getManifest(): KitManifest
    {
        if (null === $this->manifest) {
            $this->manifest = null !== $this->kit
                ? $this->kit->manifest
                : KitManifest::fromJson((new Filesystem())->readFile(Path::join($this->kitDir, 'manifest.json')));
        }

        return $this->manifest;
    }

    /**
     * @return array<string, Recipe> keyed by recipe name (its directory name), sorted by name
     */
    public function getRecipes(): array
    {
        $recipes = [];
        foreach ($this->getKit()->getRecipes() as $recipe) {
            $recipes[$recipe->name] = $recipe;
        }
        ksort($recipes);

        return $recipes;
    }

    public function getRecipe(string $name): ?Recipe
    {
        return $this->getKit()->getRecipe($name);
    }

    /**
     * The README examples of a recipe: every fenced block whose info string carries a JSON object.
     *
     * Keep the fence options and report parsing failures so both consumers export the same example IDs.
     *
     * @return list<array{id: string, language: string, code: string, options: array<array-key, mixed>}>
     */
    public function getExamples(Recipe $recipe): array
    {
        if (null === $recipe->doc) {
            return [];
        }

        return ReadmeExamples::extract($recipe->name, $recipe->doc);
    }

    /** @return list<array{id: string, language: string, code: string, options: array<array-key, mixed>}> */
    public function getPreviewExamples(Recipe $recipe): array
    {
        return array_values(array_filter($this->getExamples($recipe), static fn (array $example): bool => true === ($example['options']['preview'] ?? null)));
    }

    /**
     * @return array{id: string, language: string, code: string, options: array<array-key, mixed>}|null
     */
    public function getExample(string $recipe, string $id): ?array
    {
        if (null === $recipeObject = $this->getRecipe($recipe)) {
            return null;
        }

        foreach ($this->getExamples($recipeObject) as $example) {
            if ($example['id'] === $id) {
                return $example;
            }
        }

        return null;
    }
}
