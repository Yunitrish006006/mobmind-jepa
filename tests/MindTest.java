package nano;

import java.util.UUID;

public class MindTest {
    private static void splitLineage(){
        Mind root=Mind.initial("slime",new UUID(0,1));
        Mind left=root.split(new UUID(0,2)),right=root.split(new UUID(0,3));
        Mind child=left.split(new UUID(0,4)),cousin=right.split(new UUID(0,5));
        Mind unrelated=Mind.initial("slime",new UUID(0,6)).split(new UUID(0,7)).split(new UUID(0,8));
        assert !unrelated.related(child) && !child.related(unrelated);
        assert child.related(root) && child.related(right) && child.related(cousin);
        assert !child.split(new UUID(0,9)).related(root);
    }
    private static void convertedLineage(){
        Mind a=Mind.initial("tadpole",new UUID(0,1)),b=Mind.initial("tadpole",new UUID(0,2));
        Mind parent=Mind.offspring(a,b,new UUID(0,3));
        Mind child=Mind.offspring(parent,Mind.initial("tadpole",new UUID(0,4)),new UUID(0,5));
        Mind frog=child.asSpecies("frog").hurt("mob","overworld",1,2,3).successor(100);
        assert frog.related(child) && frog.related(parent) && frog.related(a) && b.related(frog);
        assert frog.parents().equals(child.parents());
    }
    public static void main(String[] args) {
        splitLineage();
        convertedLineage();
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
