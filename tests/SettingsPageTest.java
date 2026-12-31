package nano;

import dev.totem.core.api.v1.settings.EntitySettingsProvider.*;
import net.minecraft.SharedConstants;
import net.minecraft.server.Bootstrap;
import java.util.*;

public final class SettingsPageTest {
    public static void main(String[] args) throws Exception {
        SharedConstants.tryDetectVersion();
        Bootstrap.bootStrap();
        var original=new Settings(Settings.Mode.FULL,Settings.defaults(),47,
                Scheduler.Profile.AUTO,123,1,2,Places.Mode.OFF);
        var hybrid=original.selection(Settings.Mode.HYBRID,Set.of(Species.COW,Species.BAT));
        assert !hybrid.enabled(Species.WOLF) && hybrid.enabled(Species.BAT);
        assert hybrid.chance()==47 && hybrid.budget()==123 && hybrid.workers()==1 && hybrid.limit()==2;
        assert original.enabled(Species.WOLF) && !hybrid.mode(Settings.Mode.TEST).enabled(Species.COW);
        assert hybrid.mode(Settings.Mode.FULL).enabled(Species.WOLF);
        hybrid.write();
        assert Settings.read().equals(hybrid);
        var page=JepaSettingsPage.snapshot(original,new int[Species.values().length]);
        assert page.mode()==Mode.ALL && page.rows().size()==48;
        assert page.rows().stream().filter(r -> r.lock()==Lock.OPEN).count()==(Ecology.ENABLED?48:6);
        assert page.rows().stream().filter(Row::defaultSelected).count()==3;
        assert page.rows().stream().map(Row::entity).distinct().count()==48;
        assert JepaSettingsPage.snapshot(hybrid,new int[48]).mode()==Mode.CUSTOM;
        assert JepaSettingsPage.snapshot(original.mode(Settings.Mode.TEST),new int[48]).mode()==Mode.NONE;
        System.out.println("JEPA settings selection and persistence OK, ecology="+Ecology.ENABLED);
    }
}
