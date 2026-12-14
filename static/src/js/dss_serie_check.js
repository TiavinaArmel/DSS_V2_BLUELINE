odoo.define('dss_v2.serie_check', function (require) {
"use strict";

/* Widget de la case à cocher des numéros de série de l'assistant DSS.
 *
 * Il ne porte AUCUNE règle métier. Il fait deux choses, et rien d'autre :
 *   1. il met à jour le compteur et l'état d'en-tête à chaque clic, sans
 *      aller-retour serveur ;
 *   2. il refuse une case au-delà de la quantité cible, et redécoche
 *      aussitôt la case.
 *
 * Le serveur reste maître : l'onchange, action_valider() et les contrôles
 * d'envoi et de validation refont tous les contrôles. Si ce fichier n'est
 * pas chargé, la case redevient une case booléenne ordinaire (Odoo 10
 * retombe sur le widget du type de champ quand le nom est inconnu) et le
 * wizard reste utilisable, avec deux clics.
 */

var core = require('web.core');
var session = require('web.session');
var form_widgets = require('web.form_widgets');

function journal() {
    if (!session.debug) { return; }
    var args = ['[DSS serie]'];
    for (var i = 0; i < arguments.length; i++) {
        args.push(arguments[i]);
    }
    console.log.apply(console, args);
}

var DssSerieCheck = form_widgets.FieldBoolean.extend({

    // Remplace le gestionnaire « click » de FieldBoolean (les events d'une
    // sous-classe ne sont pas fusionnés avec ceux du parent) : le clic est
    // filtré avant d'écrire la valeur.
    events: {
        'click': function (event) {
            var nouveau = this.$checkbox.prop('checked');
            var ancien = !!this.get('value');
            if (nouveau === ancien) { return; }
            var etat = this._dss_etat(nouveau);
            if (!etat) {
                // Refus : la case revient à son état, rien n'est écrit.
                event.preventDefault();
                event.stopPropagation();
                this.$checkbox.prop('checked', ancien);
                return;
            }
            journal('case', nouveau ? 'cochée' : 'décochée', etat.total,
                    '/', etat.cible);
            this.internal_set_value(nouveau);
            // Mise à jour du compteur différée : Odoo peut re-rendre la
            // ligne après l'onchange et effacer le texte écrit dans le DOM.
            // La mise à jour synchrone du refus (ci-dessus) reste inchangée.
            var self = this;
            setTimeout(function () {
                self._dss_en_tete(etat);
            }, 0);
        },
    },

    // ------------------------------------------------------------------
    // Lecture de l'écran : cible, total coché, formulaire extérieur
    // ------------------------------------------------------------------
    _dss_contexte: function () {
        var dataset = this.view && this.view.dataset;
        if (!dataset || !dataset.parent_view || !dataset.ids) { return null; }
        var form = dataset.parent_view;
        var cible = null;
        if (form.fields && form.fields.qty_cible) {
            cible = Math.round(form.fields.qty_cible.get('value') || 0);
        } else if (form.datarecord) {
            cible = Math.round(form.datarecord.qty_cible || 0);
        }
        var moi = this.view.datarecord ? this.view.datarecord.id : null;
        var ancien = !!this.get('value');
        var total = 0;
        for (var i = 0; i < dataset.ids.length; i++) {
            var id = dataset.ids[i];
            var coche;
            if (id === moi) {
                coche = ancien;
            } else {
                var cache = dataset.get_cache(id);
                coche = !!(cache && cache.values && cache.values.selected);
            }
            if (coche) { total += 1; }
        }
        return {form: form, cible: cible, total: total};
    },

    /* Total après le clic, ou null si la case doit être refusée. */
    _dss_etat: function (nouveau) {
        var etat = this._dss_contexte();
        if (!etat) { return null; }
        if (!etat.cible) { return null; }
        var total = etat.total + (nouveau ? 1 : -1);
        if (total > etat.cible) {
            this._dss_message(etat.form,
                "Quantité maximale atteinte : " + etat.cible + " numéros.");
            journal('refus', total, '>', etat.cible);
            return null;
        }
        etat.total = total;
        return etat;
    },

    // ------------------------------------------------------------------
    // Affichage : même texte que le serveur, sans onchange
    // ------------------------------------------------------------------
    _dss_texte: function (form, nom, texte) {
        var champ = form.fields && form.fields[nom];
        if (champ && champ.$el && champ.$el.length) {
            champ.$el.text(texte);
        }
    },

    _dss_en_tete: function (etat) {
        var manque = etat.cible - etat.total;
        var libelle;
        if (manque === 0) {
            libelle = "Complet";
        } else {
            libelle = manque === 1 ? "Il manque 1 numéro"
                                   : "Il manque " + manque + " numéros";
        }
        this._dss_texte(etat.form, 'serie_compteur',
                        etat.total + " / " + etat.cible);
        this._dss_texte(etat.form, 'serie_etat', libelle);
    },

    _dss_message: function (form, texte) {
        var champ = form.fields && form.fields.serie_etat;
        if (!champ || !champ.$el || !champ.$el.length) { return; }
        var $alerte = champ.$el.siblings('.dss_serie_alerte');
        if (!$alerte.length) {
            $alerte = $('<div class="dss_serie_alerte text-danger small"/>')
                .insertAfter(champ.$el);
        }
        $alerte.text(texte).show();
        window.clearTimeout($alerte.data('dss_timeout'));
        $alerte.data('dss_timeout', window.setTimeout(function () {
            $alerte.hide();
        }, 3000));
    },
});

core.form_widget_registry.add('dss_serie_check', DssSerieCheck);

return {
    DssSerieCheck: DssSerieCheck,
};

});
