package nano;

import java.io.IOException;
import java.nio.file.Path;
import java.util.Arrays;
import java.util.Random;

public final class PlannerTest {
    private record Expected(int index,float risk,boolean reranked) {}

    private static double utility(Model model,Planner.Input in,float[] latent) {
        return (.35+.20*in.curiosity)*model.space(latent)-in.aversion*model.risk(latent);
    }
    // Independent v0.6 reference. Compute a complete prediction for each
    // candidate, then stable-sort and simulate the two winning paths.
    private static Expected reference(Model model,Planner.Input in) {
        if(model==null || !model.scored)return new Expected(in.reflex,0,false);
        Model.State[] predictions=new Model.State[in.count];
        Integer[] order=new Integer[in.count];
        double[] scores=new double[in.count];
        float[] risks=new float[in.count];
        for(int i=0;i<in.count;i++){
            Model.State state=predictions[i]=new Model.State();
            model.predict(state,in.obs,in.actions[i]);
            scores[i]=in.bases[i]+utility(model,in,state.prediction);
            risks[i]=model.risk(state.prediction);
            order[i]=i;
        }
        Arrays.sort(order,(a,b)->Double.compare(scores[b],scores[a]));
        for(int rank=0;in.depth>1 && rank<Math.min(2,in.count);rank++){
            int i=order[rank];
            Model.State state=predictions[i];
            float[] command=in.actions[i].clone();
            float heading=in.yaw+command[7]*180;
            for(int k:new int[]{4,7,8,10,12})command[k]=0;
            command[14]=(float)Math.sin(Math.toRadians(heading));
            command[15]=(float)Math.cos(Math.toRadians(heading));
            double total=scores[i]-in.bases[i],scale=1,weight=1;
            for(int h=1;h<in.depth;h++){
                weight*=.65;
                model.step(state,state.prediction,command);
                total+=weight*utility(model,in,state.prediction);
                scale+=weight;
            }
            scores[i]=in.bases[i]+total/scale;
        }
        boolean reranked=in.count>1 && scores[order[1]]>scores[order[0]];
        int winner=order[reranked?1:0];
        return new Expected(winner,risks[winner],reranked);
    }
    private static void check(Planner planner,Model model,Planner.Input in,Expected expected) {
        int actual=planner.choose(model,in);
        assert actual==expected.index : actual+" != "+expected;
        assert Float.floatToRawIntBits(planner.risk)==Float.floatToRawIntBits(expected.risk)
            : planner.risk+" != "+expected;
    }
    private static void fill(Planner.Input in,Random random,int sample) {
        in.count=1+sample%5;
        in.depth=1+(sample/5)%5;
        in.curiosity=random.nextFloat();
        in.aversion=2+random.nextDouble()*4;
        in.yaw=random.nextFloat()*720-360;
        for(int i=0;i<in.obs.length;i++)in.obs[i]=random.nextFloat()*2-1;
        in.reflex=0;
        for(int i=0;i<in.count;i++){
            in.bases[i]=sample%3==0?0:-random.nextDouble();
            if(in.bases[i]>in.bases[in.reflex])in.reflex=i;
            for(int j=0;j<16;j++)in.actions[i][j]=random.nextFloat()*2-1;
        }
        // Exercise strict first-wins tie handling, including a single action.
        if(sample%13==0)for(int i=1;i<in.count;i++){
            System.arraycopy(in.actions[0],0,in.actions[i],0,16);
            in.bases[i]=in.bases[0];
            in.reflex=0;
        }
    }
    public static void main(String[] args) throws IOException {
        Model active=new Model(Path.of(args[0])),previous=new Model(Path.of(args[1]));
        Planner planner=new Planner();
        Planner.Input source=new Planner.Input(),snapshot=new Planner.Input();
        Random random=new Random(61026);
        int reranked=0;
        for(int sample=0;sample<1250;sample++){
            fill(source,random,sample);
            Expected expected=reference(active,source),old=reference(previous,source);
            if(expected.reranked)reranked++;
            if(sample%13==0)assert expected.index==0;
            snapshot.copyFrom(source);
            assert snapshot.count==source.count && snapshot.depth==source.depth;
            assert snapshot.yaw==source.yaw && snapshot.curiosity==source.curiosity;
            assert snapshot.aversion==source.aversion && snapshot.reflex==source.reflex;
            assert Arrays.equals(snapshot.obs,source.obs) && snapshot.obs!=source.obs;
            assert snapshot.bases!=source.bases;
            for(int i=0;i<source.count;i++){
                assert snapshot.bases[i]==source.bases[i] && snapshot.actions[i]!=source.actions[i];
                assert Arrays.equals(snapshot.actions[i],source.actions[i]);
            }
            fill(source,random,4);
            check(planner,active,snapshot,expected);
            check(planner,previous,snapshot,old);
            check(planner,null,snapshot,new Expected(snapshot.reflex,0,false));
            check(planner,active,snapshot,expected);
        }
        System.out.println("Planner parity, snapshot isolation and reuse OK, 1250 cases, reranked="+reranked);
    }
}
