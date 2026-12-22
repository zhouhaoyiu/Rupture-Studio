function destRoot=run_hn_previous(author,lib,destRoot)
% Open this file in MATLAB and click Run. The original IDS files are read only.
home=fileparts(mfilename('fullpath'));
if nargin<1 || isempty(author)
 author=getenv('IDS_CODES');
 if isempty(author),author=fullfile(home,'..','..','work','rupture','raw','Automatic Inversion Codes','Inversion Codes');end
 if ~isfile(fullfile(author,'ids_data.m')),author=uigetdir(home,'选择 IDS 2020 原包的 Inversion Codes 目录');end
 if isequal(author,0),destRoot='';return;end
end
if nargin<2 || isempty(lib)
 lib=fullfile(home,'..','会宁格林函数-双精度','green_func');
 if ~isfile(fullfile(lib,'GreenInfo.dat')), lib=uigetdir(home,'选择会宁双精度库的 green_func 目录');end
 if isequal(lib,0),destRoot='';return;end
end
[ok,q]=fileattrib(author);assert(ok);author=q.Name;
[ok,q]=fileattrib(lib);assert(ok);lib=q.Name;
assert(isfile(fullfile(author,'ids_data.m'))&&isfile(fullfile(author,'IDS_2020.m')),'请选择原程序目录。')
info=jsondecode(fileread(fullfile(home,'verification.json')));
for j=1:15
 f=fullfile(lib,sprintf('grn_d%d',j));fid=fopen(f,'rb');assert(fid>=0,'缺少深度文件。')
 buf=fread(fid,inf,'*uint8');fclose(fid);
 md=java.security.MessageDigest.getInstance('SHA-256');md.update(typecast(buf,'int8'));
 dg=lower(reshape(dec2hex(typecast(md.digest(),'uint8'),2)',1,[]));
 assert(strcmp(dg,info.layers(j).sha256),'库文件与本次复算的 15 层格林函数不一致，请选择随附双精度库。')
end
if nargin<3, destRoot=tempname(home);[ok,msg]=mkdir(destRoot);assert(ok,msg); end
assert(isfolder(destRoot)&&~isfile(fullfile(destRoot,'plane1.mat')),'请使用新任务文件夹。')
initial=pwd;paths=path;
onExit=onCleanup(@()restore_env(initial,paths));
addpath(genpath(author));
fid=fopen(fullfile(author,'seekg_wang.m'),'rb');assert(fid>=0)
code=char(fread(fid,inf,'*uint8')');fclose(fid);
code=strrep(code,'\GreenInfo.dat','/GreenInfo.dat');
code=strrep(code,'\grn_d','/grn_d');
code=strrep(code,'num2str(round(depg(ndep)))','num2str(ndep)');
assert(contains(code,'num2str(ndep)'),'未识别原程序版本。')
fid=fopen(fullfile(destRoot,'seekg_wang.m'),'wb');assert(fid>=0)
fwrite(fid,uint8(code));fclose(fid);
cd(destRoot);clear seekg_wang;rehash
assert(strcmp(which('seekg_wang'),fullfile(destRoot,'seekg_wang.m')))
load(fullfile(home,'input.mat'),'acc','mm','loca','earth');

% The first 18 s of each original accelerogram defined its pre-event mean.
% The supplied acc was converted to m/s^2 then resampled from 100 Hz to 2 Hz.
assert(isequal(size(acc),[360 60]) && isequal(size(loca),[20 2]) && all(isfinite(acc(:))))
refEpi=[35.79 105.38];refDepth=11.5*sind(45);
srate=2; grid=[15 19];gridsize=[1 1];mag=5.8;flh=[.08 .45];
Dname='20261214051319';Event='2026/12/14 05:13:19 UTC+8';
faults=[75 45 95;248 45 85]; n=20;
[B,A]=butter(3,flh);
dis=integrate_spectrum(acc,2,srate);
u=dis(41:160,:);ob=filter(B,A,u);power=sum(ob.^2);
assert(all(power>0))
[xx,yy,zz]=ndgrid(-4:4,-4:4,1:15);
pos=[xx(:),yy(:),(zz(:)-.5)*sind(45)];
loc=[refEpi(1)+pos(:,2)/111.195 refEpi(2)+pos(:,1)/111.195/cosd(refEpi(1))];
foldID=mod(0:n-1,5)+1; scores=zeros(6,size(loc,1));
for ip=1:2
 fprintf('Point-source scan %d/2\n',ip);
 for first=1:243:size(pos,1)
  ids=first:min(first+242,size(pos,1));
  gp=operators(loca,loc(ids,:),pos(ids,3),earth,faults(ip,:),lib);
  test=filter([.25 .5 .25],1,filter(B,A,gp)*3e16);
  cross=squeeze(sum(ob.*test))./power';
  energy=squeeze(sum(test.^2))./power';
  assert(all(isfinite(energy(:))))
  for f=0:5
   train=repmat(foldID~=f,1,3);
   scores(f+1,ids)=scores(f+1,ids)+.5*max(0,sum(cross(train,:))).^2./sum(energy(train,:))/nnz(train);
  end
 end
end
assert(all(isfinite(scores(:))))
[~,best]=max(scores,[],2);
save('search.mat','scores','best','loc','pos','foldID','-v7');
survey=table(xx(:),yy(:),pos(:,3),loc(:,1),loc(:,2),scores(1,:)','VariableNames',{'east_km','north_km','depth_km','lat','lon','fit_score'});
writetable(survey,'search.csv');
summary=zeros(2,9);
for ip=1:2
 fault=faults(ip,:);keys=unique(best);holdout=zeros(size(ob));
 for key=keys'
  epi=loc(key,:);depth=pos(key,3);source=[zz(key) 10];index=source(1)+15*9;
  [locasub,locadep]=get_subloca(fault,grid([2 1]),gridsize,[1 source([2 1])],loca,epi);
  locadep=locadep+(depth-locadep(index));
  assert(norm(locasub(index,:)-epi)<1.e-5 && max(abs(locadep-repmat((.5:14.5)'*sind(45),19,1)))<1.e-5);
  miu=interp1(earth(:,1),earth(:,4),locadep).*interp1(earth(:,1),earth(:,3),locadep).^2*1e9;
  gp=operators(loca,locasub,locadep,earth,fault,lib);
  G=filter(B,A,gp)*3e16;
  for f=find(best==key)'-1
   train=repmat(foldID~=f,1,3);
   fprintf('Plane %d/2, fold %d/5, grid node %d\n',ip,f,key)
   [r,kkt]=frontfit(ob(:,train),G(:,train,:),index);
   z=forward_hn(G,r);
   if f~=0
    holdout(:,~train)=z(:,~train);
   else
    syn=z;substf=zeros(256,285);substf(1:size(r,1),:)=r*3e16;stf=sum(substf,2);
    slip=reshape(sum(r),grid);Moment=sum(slip(:).*miu)*1e6;mw=m2m(Moment);
    ratio=sum((ob(:)-syn(:)).^2)/sum(ob(:).^2);equal=mean(sum((ob-syn).^2)./power);
    method='HN constrained nonnegative multi-window fit';tag='front';plane=ip;
    target=fullfile(destRoot,sprintf('np%d',ip));mkdir(target);
    slip_model=Slip_Info(epi,depth,grid,gridsize,source,locasub,locadep,fault,slip,substf,Moment,mw,Dname,earth,Event,[target filesep]);
    save(fullfile(destRoot,sprintf('plane%d.mat',ip)),'ob','syn','grid','gridsize','source','loca','mm','miu','earth','srate','epi','depth','fault','mag','flh','locadep','locasub','Event','Dname','slip','slip_model','stf','substf','mw','Moment','method','tag','plane','refEpi','refDepth','ratio','equal','kkt','-v7')
    % Run the unchanged author inversion at the very same candidate centre.
    [slipIds,~,histIds,synIds,obsIds]=ids_data(u,gp,loca,srate,grid,gridsize,source,60,miu,flh,30,mag);
    assert(norm(obsIds-ob,'fro')<1e-10)
    incIds=histIds(:,:,end);
    save(fullfile(destRoot,sprintf('ids_control%d.mat',ip)),'incIds','slipIds','synIds','obsIds','-v7');
    summary(ip,1:7)=[ip,fault(1),mw,max(slip(:)),ratio,equal,sum((ob(:)-synIds(:)).^2)/sum(ob(:).^2)];
   end
  end
 end
 cvRatio=sum((holdout(:)-ob(:)).^2)/sum(ob(:).^2);cvEqual=mean(sum((holdout-ob).^2)./power);
 assert(all(isfinite(holdout(:))) && all(sum(holdout.^2)>0))
 summary(ip,8:9)=[cvRatio,cvEqual];
 save(fullfile(destRoot,sprintf('plane%d.mat',ip)),'holdout','foldID','cvRatio','cvEqual','-append');
end
writetable(array2table(summary,'VariableNames',{'plane','strike','Mw','peak_m','all_ratio','equal_ratio','original_IDS_new_centre','held_ratio','held_equal'}),'summary.csv')
disp(summary);disp(destRoot);disp('HN_SEARCH_OK')
end

function [r,kkt]=frontfit(o,g,c)
% Model 1-km cells and 5 nonnegative time windows. Fit training data only.
[di,st]=ind2sub([15 19],1:285);x=abs(di-di(c));y=abs(st-st(c));
dst=hypot(x,y);ix=find(dst<=7);
edge=hypot(max(x(ix)-.5,0),max(y(ix)-.5,0));
at=reshape(edge'/3+(0:.5:2),1,[]);
idx=repmat(ix,1,5);time=(0:.5:12)';
pulse=max(0,1-abs(time-at)/.5);pulse=pulse./sum(pulse);
F=zeros(size(o,1),size(o,2),numel(idx));
for k=1:numel(time)
 j=find(pulse(k,:)>0);
 if ~isempty(j)
  F(k:end,:,j)=F(k:end,:,j)+g(1:end+1-k,:,idx(j)).*reshape(pulse(k,j),1,1,[]);
 end
end
w=sum(o.^2).^(-.375);w=w/norm(o.*w,'fro');
F=reshape(F.*w,numel(o),[]);b=reshape(o.*w,[],1);
H=F'*F;rhs=F'*b;
H=H+diag(2*median(diag(H))*(1+(dst(idx)/3).^2));
L=chol(H,'lower');[sl,~,~,flag]=lsqnonneg(L',L\rhs);
grad=H*sl-rhs;kkt=norm(min(sl,grad),inf);
assert(flag>0 && kkt<1e-7 && all(isfinite(sl)) && max(sl)>0)
r=zeros(numel(time),285);
r(:,ix)=sum(reshape(pulse.*sl',numel(time),length(ix),5),3);
assert(all(r(:)>=0))
assert(norm(F*sl-reshape(forward_hn(g,r).*w,[],1))<1e-9);
end

function z=forward_hn(G,r)
z=zeros(size(G,1),size(G,2));
for j=find(sum(r,1)>0),z=z+filter(r(:,j),1,G(:,:,j));end
end


function gp=operators(loca,locasub,dep,earth,fault,lib)
% Use original IDS source conventions and ten basis functions.
n=size(loca,1);N=size(locasub,1);pathg=[lib filesep];
M=fp2mt_zh(1,fault(1),fault(2),fault(3));
sta=repmat(loca,N,1);sub=repmat_zh(locasub,n);
da=da_zh(sta,sub,1);back=da_zh(sub,sta,1);assert(max(da(:,1))<85);
[g,~]=seekg_wang(pathg,[repmat_zh(dep,n),da],M,2);
sf=reshape(sind(back(:,2)+180),1,1,[]);cf=reshape(cosd(back(:,2)+180),1,1,[]);
g=g(1:256,:,:);
rot=cat(2,g(:,2,:).*sf-g(:,3,:).*cf,g(:,2,:).*cf+g(:,3,:).*sf,g(:,1,:));
vel=reshape(permute(reshape(rot,[256 3 n N]),[1 3 2 4]),256,3*n,N);
mu=interp1(earth(:,1),earth(:,4),dep).*interp1(earth(:,1),earth(:,3),dep).^2*1e9;
L=512;f=[0:L/2 -L/2+1:-1]'*2/L;
mask=abs(f)>.03 & abs(f)<1; k=zeros(L,1);
k(mask)=(.5-.5*cos(pi*min(1,(abs(f(mask))-.03)/.04)))./(2i*pi*f(mask));
gp=zeros(120,3*n,N);
for j=1:N
 z=real(ifft(fft(vel(:,:,j),L).*k));gp(:,:,j)=z(1:120,:)*mu(j)/3e10;
end
end

function restore_env(initial,paths)
cd(initial);path(paths);clear seekg_wang
end
function y=integrate_spectrum(x,order,sr)
 L=size(x,1); N=2^nextpow2(L*2);
 z=fft(x,N);f=[0:N/2 -N/2+1:-1]'*sr/N;
 mask=abs(f)>.03 & abs(f)<sr/2;
 k=zeros(N,1);
 k(mask)=(.5-.5*cos(pi*min(1,(abs(f(mask))-.03)/.04)))./(2i*pi*f(mask)).^order;
 y=real(ifft(z.*k));y=y(1:L,:);
end
