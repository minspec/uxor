<?php

declare(strict_types=1);

namespace App\Tests\Contract\Support;

use App\Tests\Contract\TwigAstContractAnalyzer;
use Symfony\UX\TwigComponent\Twig\ComponentNode;
use Twig\Node\Expression\FunctionExpression;
use Twig\Node\Node;

/**
 * Scans Twig ComponentNode tags and expressions for `ux_icon()` and `ux:icon` component invocations.
 *
 * @phpstan-import-type ComponentNameResolution from TwigAstContractAnalyzer
 */
final class IconComponentScanner
{
    public static function scanComponentNode(ComponentNode $node, BranchState $branch, AuditRun $run): void
    {
        $ctx = LookupResolutionContext::fromBranch($branch, $run);
        $resolved = ComponentNameResolver::resolve($node->getNode('component'), $ctx);
        $propsNode = $node->hasNode('props') ? $node->getNode('props') : null;
        self::auditResolvedComponent($resolved, $propsNode, $node, $ctx, $run);

        if (null !== $propsNode) {
            self::scanExpression($propsNode, $branch, $run);
        }
    }

    public static function scanExpression(Node $node, BranchState $branch, AuditRun $run): void
    {
        if ($node instanceof FunctionExpression) {
            self::scanFunctionCall($node, $branch, $run);
        }
        foreach ($node as $child) {
            self::scanExpression($child, $branch, $run);
        }
    }

    private static function scanFunctionCall(FunctionExpression $node, BranchState $branch, AuditRun $run): void
    {
        $fnName = (string) $node->getAttribute('name');
        $args = $node->getNode('arguments');
        $ctx = LookupResolutionContext::fromBranch($branch, $run);

        if ('ux_icon' === $fnName) {
            ++$run->checked;
            IconExpressionValidator::validate(AstNodeHelper::namedOrPositionalArg($args, '0', 'name'), $node->getTemplateLine(), $ctx, $run);

            return;
        }
        if ('component' !== $fnName) {
            return;
        }
        $compArg = AstNodeHelper::namedOrPositionalArg($args, '0', 'name');
        $propsNode = AstNodeHelper::namedOrPositionalArg($args, '1', 'props');
        if (null === $compArg) {
            ++$run->checked;
            $run->problems[] = \sprintf('%s:%d: dynamic component() call without a component name cannot be verified not to render ux:icon', $run->templatePath, $node->getTemplateLine());

            return;
        }
        self::auditResolvedComponent(ComponentNameResolver::resolve($compArg, $ctx), $propsNode, $node, $ctx, $run);
    }

    /** @param ComponentNameResolution $resolved */
    private static function auditResolvedComponent(
        array $resolved,
        ?Node $propsNode,
        Node $callNode,
        LookupResolutionContext $ctx,
        AuditRun $run,
    ): void {
        $line = $callNode->getTemplateLine();
        $audited = false;
        if (\in_array('ux:icon', $resolved['names'], true)) {
            ++$run->checked;
            $audited = true;
            self::auditProps($propsNode, $line, $ctx, $run);
        }
        if ($resolved['unresolved']) {
            if (!$audited) {
                ++$run->checked;
            }
            $label = $callNode instanceof FunctionExpression ? 'component()' : 'component';
            $run->problems[] = \sprintf('%s:%d: dynamic %s name cannot be statically verified not to render ux:icon (%s)', $run->templatePath, $line, $label, $resolved['reason'] ?? 'unresolvable expression');
        }
    }

    private static function auditProps(?Node $propsNode, int $line, LookupResolutionContext $ctx, AuditRun $run): void
    {
        $resolvedProps = StaticPropExtractor::resolveNamedProp($propsNode, 'name', $ctx->versions, $ctx->versionBindings);
        if (null === $resolvedProps) {
            IconExpressionValidator::validate(null, $line, $ctx, $run);

            return;
        }
        foreach ($resolvedProps as $propInfo) {
            IconExpressionValidator::validate($propInfo['expr'], $line, $ctx->withVersions($propInfo['versions']), $run);
        }
    }
}
