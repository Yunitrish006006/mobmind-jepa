package nano;

import java.util.UUID;

public class MindTest {
    public static void main(String[] args) {
        Mind start=Mind.initial("cow",new UUID(13,78));
        Mind first=start.hurt("lava","overworld",3,8,70)
                        .hurt("fall","overworld",7,8,90)
                        .hurt("mob","overworld",7,8,91);
        Mind next=first.successor(150);
        assert next.life()==2 && next.lineage().equals(start.lineage());
        assert next.temperament()==start.temperament();
        assert next.heat()==1 && next.falls()==1 && next.attacks()==1;
        assert next.aversion()>start.aversion();
        assert Math.abs(next.echo("overworld",7,8,150)-.35)<1e-5;
        assert next.echo("nether",7,8,150)==0;
        assert next.echo("overworld",7,8,2550)==0;
        assert next.echo("overworld",7,8,151)>next.echo("overworld",7,9,151);
        assert next.successor(160).trace()<next.trace();
        assert first.injuries()==3 && start.injuries()==0;
        System.out.println("Cognition identity, preferences, location and decay OK");
    }
}
