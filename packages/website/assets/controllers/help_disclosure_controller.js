import { Controller } from '@hotwired/stimulus';
import { isCachedCopy, isKeptOnCache } from '../lib/uxor-turbo.js';

export default class extends Controller {
    connect() {
        if (isCachedCopy(this, 'data-help-open')) {
            this.element.open = false;
        }
        this.remember();
    }

    remember() {
        this.element.toggleAttribute('data-help-open', this.element.open);
    }

    beforeCache() {
        if (!isKeptOnCache(this.element)) {
            this.element.open = false;
            this.remember();
        }
    }
}
