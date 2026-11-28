// Copyright (C) 2026 cxtra contributors. SPDX-License-Identifier: AGPL-3.0-only
// Domain operations live here; schema-specific documents remain one operation per file.
import { call } from "./request";
export const packages = (variables) => call("gradingPackages", variables);
export const submissions = (variables) =>
  call("myGradingSubmissions", variables);
export const submission = (id) => call("myGradingSubmission", { id });
export const progress = (id) =>
  call("myGradingSubmissionProgress", { submissionId: id });
export const results = (id) => call("myGradingResults", { submissionId: id });
export const config = () => call("publicConfig");
export const submitGrading = (variables) =>
  call("submitMyGradingSubmission", variables);
export const holdings = (variables) => call("myStorageHoldings", variables);
export const storageOffer = (submissionId) =>
  call("myStorageOffer", { submissionId });
export const requestStorage = (variables) =>
  call("requestMyStorageHolding", variables);
export const changeStorage = (variables) =>
  call("changeMyStorageHolding", variables);
export const auctions = (variables) => call("auctionPreviews", variables);
export const auction = (id) => call("auctionPreview", { id });
export const follow = (id) =>
  call("followAuctionPreview", {
    id,
    clientReference: crypto.randomUUID(),
    operationsConfirmed: true,
  });
export const follows = (variables) => call("myAuctionFollows", variables);
export const unfollow = (id) => call("unfollowMyAuctionPreview", { id });
export const requests = (variables) => call("buyingRequests", variables);
export const myRequests = (variables) => call("myBuyingRequests", variables);
export const publishRequest = (variables) =>
  call("publishBuyingRequest", variables);
export const closeRequest = (row) =>
  call("closeBuyingRequest", { id: row.id, expectedRevision: row.revision });
export const proposals = (requestId, beforeId) =>
  call("buyingRequestProposals", { requestId, beforeId });
export const myProposals = (variables) => call("myBuyingProposals", variables);
export const propose = (variables) => call("submitBuyingProposal", variables);
export const favorites = (variables) => call("favorites", variables);
export const saveFavorite = (productId, saved) =>
  call("setFavorite", { productId, saved });
export const cases = (variables) => call("myGradingCases", variables);
export const caseDetail = (id) => call("myGradingCase", { id });
export const caseHistory = (id, beforeId) =>
  call("myGradingCaseHistory", { id, beforeId });
export const openCase = (variables) => call("openMyGradingCase", variables);

export const caseMessage = (variables) =>
  call("addMyGradingCaseMessage", variables);
export const withdrawCase = (variables) =>
  call("withdrawMyGradingCase", variables);

export const isFavorite = (productId) => call("isFavorite", { productId });
